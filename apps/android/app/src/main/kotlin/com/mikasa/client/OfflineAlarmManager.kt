package com.mikasa.client

import java.time.Instant
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime

/**
 * Deterministic offline alarm vs reminder scheduling model and Clock-handoff fallback.
 *
 * Uses UTC integer milliseconds for persistence and IANA timezone IDs (default Asia/Kolkata)
 * for local wall-clock resolution. Never assumes cross-device clock equality.
 *
 * Canonical requirements: reference/kit/MIKASA.md §§06, 08, 09, 15.
 */
enum class ScheduleKind {
    /** Time-critical alarm; never silently downgraded if exact alarm permission is missing. */
    EXACT_ALARM,

    /** Routine local reminder; may use inexact scheduling unless exact delivery is requested. */
    LOCAL_REMINDER
}

sealed class AlarmExecutionRoute {
    data object NativeExactAlarm : AlarmExecutionRoute()
    data object InexactLocalReminder : AlarmExecutionRoute()
    data class ClockHandoffRequired(val reason: String) : AlarmExecutionRoute()
}

/**
 * Persisted schedule occurrence keyed by `scheduleId:revision:utcMs` for deduplication.
 */
data class AlarmOccurrence(
    val scheduleId: String,
    val revision: Int,
    val utcMs: Long,
    val timezoneId: String = TimezoneResolver.DEFAULT_TIMEZONE_ID,
    val kind: ScheduleKind,
    val labelRef: String,
    val enabled: Boolean = true
) {
    init {
        require(scheduleId.isNotBlank()) { "scheduleId must not be blank" }
        require(':' !in scheduleId) { "scheduleId must not contain ':' separator" }
        require(revision >= 1) { "revision must be >= 1" }
        require(utcMs > 0L) { "utcMs must be positive" }
        require(labelRef.isNotBlank()) { "labelRef must not be blank" }
        ZoneId.of(timezoneId) // validates IANA zone ID eagerly
    }

    /** Deterministic occurrence deduplication key: `scheduleId:revision:utcMs`. */
    val occurrenceId: String
        get() = "$scheduleId:$revision:$utcMs"
}

/**
 * Pure specification for an explicit Android Clock app handoff (`ACTION_SET_ALARM`).
 * `skipUi` is always false so the user explicitly sees and confirms the alarm in Clock.
 */
data class ClockHandoffSpec(
    val action: String = ACTION_SET_ALARM,
    val hour: Int,
    val minute: Int,
    val message: String?,
    val skipUi: Boolean = false,
    val occurrenceId: String
) {
    init {
        require(hour in 0..23) { "hour must be in 0..23" }
        require(minute in 0..59) { "minute must be in 0..59" }
        require(!skipUi) { "Clock handoff must remain user-visible (skipUi = false)" }
        require(occurrenceId.isNotBlank()) { "occurrenceId must not be blank" }
    }

    companion object {
        const val ACTION_SET_ALARM: String = "android.intent.action.SET_ALARM"
    }
}

object TimezoneResolver {
    const val DEFAULT_TIMEZONE_ID: String = "Asia/Kolkata"
    val ASIA_KOLKATA: ZoneId = ZoneId.of(DEFAULT_TIMEZONE_ID)

    fun resolveLocalDateTimeToUtcMs(
        localDateTime: LocalDateTime,
        zoneId: ZoneId = ASIA_KOLKATA
    ): Long = localDateTime.atZone(zoneId).toInstant().toEpochMilli()

    fun resolveUtcMsToLocalDateTime(
        utcMs: Long,
        zoneId: ZoneId = ASIA_KOLKATA
    ): LocalDateTime = Instant.ofEpochMilli(utcMs).atZone(zoneId).toLocalDateTime()

    fun resolveNextOccurrenceUtcMs(
        time: LocalTime,
        nowUtcMs: Long,
        zoneId: ZoneId = ASIA_KOLKATA
    ): Long {
        val nowZoned = Instant.ofEpochMilli(nowUtcMs).atZone(zoneId)
        val todayCandidate: ZonedDateTime = nowZoned.toLocalDate().atTime(time).atZone(zoneId)
        val target = if (todayCandidate.toInstant().toEpochMilli() <= nowUtcMs) {
            nowZoned.toLocalDate().plusDays(1).atTime(time).atZone(zoneId)
        } else {
            todayCandidate
        }
        return target.toInstant().toEpochMilli()
    }
}

/**
 * Offline note draft stored locally inside encrypted device storage once wired.
 * Drafts must never be auto-uploaded to cloud services.
 */
data class OfflineNoteDraft(
    val draftId: String,
    val body: String,
    val createdAtUtcMs: Long,
    val updatedAtUtcMs: Long,
    val timezoneId: String = TimezoneResolver.DEFAULT_TIMEZONE_ID,
    val synced: Boolean = false
) {
    init {
        require(draftId.isNotBlank()) { "draftId must not be blank" }
        require(createdAtUtcMs > 0L) { "createdAtUtcMs must be positive" }
        require(updatedAtUtcMs >= createdAtUtcMs) { "updatedAtUtcMs must be >= createdAtUtcMs" }
        ZoneId.of(timezoneId)
    }
}

interface OfflineNoteDraftStore {
    fun saveDraft(draft: OfflineNoteDraft)
    fun getDraft(draftId: String): OfflineNoteDraft?
    fun listUnsynced(): List<OfflineNoteDraft>
    fun deleteDraft(draftId: String): Boolean
}

interface AlarmOccurrenceStore {
    /** Inserts occurrence if `occurrenceId` is unseen. Returns false on duplicate. */
    fun putIfAbsent(occurrence: AlarmOccurrence): Boolean
    fun get(occurrenceId: String): AlarmOccurrence?
    fun listPending(nowUtcMs: Long): List<AlarmOccurrence>
    fun markCancelled(occurrenceId: String)
}

interface AlarmPlatformScheduler {
    fun canScheduleExactAlarms(): Boolean
    fun scheduleExact(occurrence: AlarmOccurrence): Boolean
    fun scheduleReminder(occurrence: AlarmOccurrence): Boolean
    fun cancel(occurrenceId: String)
    fun presentClockHandoff(spec: ClockHandoffSpec): Boolean
}

sealed class ScheduleOutcome {
    data class ScheduledExact(val occurrenceId: String) : ScheduleOutcome()
    data class ScheduledReminder(val occurrenceId: String) : ScheduleOutcome()
    data class ClockHandoffOffered(
        val occurrenceId: String,
        val spec: ClockHandoffSpec,
        val reason: String
    ) : ScheduleOutcome()

    data class ClockHandoffUnavailable(
        val occurrenceId: String,
        val spec: ClockHandoffSpec,
        val reason: String
    ) : ScheduleOutcome()

    data class DuplicateIgnored(val occurrenceId: String) : ScheduleOutcome()
    data class ExpiredRejected(val occurrenceId: String) : ScheduleOutcome()
    data class DisabledRejected(val occurrenceId: String) : ScheduleOutcome()
}

data class RebootRescheduleReport(
    val exactAlarmGranted: Boolean,
    val rescheduledExact: List<String>,
    val rescheduledReminder: List<String>,
    val clockHandoffRequired: List<String>,
    val expiredSkipped: List<String>
)

class OfflineAlarmManager(
    private val store: AlarmOccurrenceStore,
    private val scheduler: AlarmPlatformScheduler,
    val noteDraftStore: OfflineNoteDraftStore
) {
    /**
     * Deterministic alarm vs reminder routing rule.
     * Exact alarms are NEVER silently downgraded when `canScheduleExactAlarms()` is false.
     */
    fun decideRoute(
        kind: ScheduleKind,
        exactAlarmPermissionGranted: Boolean,
        userRequestedExact: Boolean = kind == ScheduleKind.EXACT_ALARM
    ): AlarmExecutionRoute = when {
        kind == ScheduleKind.EXACT_ALARM && exactAlarmPermissionGranted ->
            AlarmExecutionRoute.NativeExactAlarm
        kind == ScheduleKind.EXACT_ALARM ->
            AlarmExecutionRoute.ClockHandoffRequired("exact_alarm_permission_denied")
        userRequestedExact && exactAlarmPermissionGranted ->
            AlarmExecutionRoute.NativeExactAlarm
        userRequestedExact ->
            AlarmExecutionRoute.ClockHandoffRequired("exact_reminder_permission_denied")
        else ->
            AlarmExecutionRoute.InexactLocalReminder
    }

    fun buildClockHandoff(
        occurrence: AlarmOccurrence,
        displayLabel: String? = null
    ): ClockHandoffSpec {
        val local = TimezoneResolver.resolveUtcMsToLocalDateTime(
            utcMs = occurrence.utcMs,
            zoneId = ZoneId.of(occurrence.timezoneId)
        )
        return ClockHandoffSpec(
            hour = local.hour,
            minute = local.minute,
            message = displayLabel?.trim()?.takeIf { it.isNotEmpty() },
            skipUi = false,
            occurrenceId = occurrence.occurrenceId
        )
    }

    fun schedule(
        occurrence: AlarmOccurrence,
        nowUtcMs: Long,
        userRequestedExact: Boolean = occurrence.kind == ScheduleKind.EXACT_ALARM,
        displayLabel: String? = null
    ): ScheduleOutcome {
        if (!occurrence.enabled) {
            return ScheduleOutcome.DisabledRejected(occurrence.occurrenceId)
        }
        if (occurrence.utcMs <= nowUtcMs) {
            return ScheduleOutcome.ExpiredRejected(occurrence.occurrenceId)
        }
        if (!store.putIfAbsent(occurrence)) {
            return ScheduleOutcome.DuplicateIgnored(occurrence.occurrenceId)
        }
        val canExact = scheduler.canScheduleExactAlarms()
        return dispatch(
            occurrence = occurrence,
            route = decideRoute(occurrence.kind, canExact, userRequestedExact),
            displayLabel = displayLabel
        )
    }

    fun cancel(occurrenceId: String) {
        scheduler.cancel(occurrenceId)
        store.markCancelled(occurrenceId)
    }

    /**
     * Re-evaluates persisted pending occurrences after device reboot.
     * Exact alarms without permission are explicitly reported for Clock handoff,
     * never silently converted to inexact alarms.
     */
    fun rescheduleAfterReboot(nowUtcMs: Long): RebootRescheduleReport {
        val exactGranted = scheduler.canScheduleExactAlarms()
        val rescheduledExact = mutableListOf<String>()
        val rescheduledReminder = mutableListOf<String>()
        val clockHandoffRequired = mutableListOf<String>()
        val expiredSkipped = mutableListOf<String>()

        for (occurrence in store.listPending(nowUtcMs)) {
            if (!occurrence.enabled) continue
            if (occurrence.utcMs <= nowUtcMs) {
                expiredSkipped += occurrence.occurrenceId
                continue
            }
            when (decideRoute(occurrence.kind, exactGranted)) {
                AlarmExecutionRoute.NativeExactAlarm -> {
                    val ok = try {
                        scheduler.scheduleExact(occurrence)
                    } catch (_: SecurityException) {
                        false
                    }
                    if (ok) {
                        rescheduledExact += occurrence.occurrenceId
                    } else {
                        clockHandoffRequired += occurrence.occurrenceId
                    }
                }
                AlarmExecutionRoute.InexactLocalReminder -> {
                    if (scheduler.scheduleReminder(occurrence)) {
                        rescheduledReminder += occurrence.occurrenceId
                    } else {
                        clockHandoffRequired += occurrence.occurrenceId
                    }
                }
                is AlarmExecutionRoute.ClockHandoffRequired -> {
                    clockHandoffRequired += occurrence.occurrenceId
                }
            }
        }

        return RebootRescheduleReport(
            exactAlarmGranted = exactGranted,
            rescheduledExact = rescheduledExact,
            rescheduledReminder = rescheduledReminder,
            clockHandoffRequired = clockHandoffRequired,
            expiredSkipped = expiredSkipped
        )
    }

    private fun dispatch(
        occurrence: AlarmOccurrence,
        route: AlarmExecutionRoute,
        displayLabel: String?
    ): ScheduleOutcome = when (route) {
        AlarmExecutionRoute.NativeExactAlarm -> {
            val scheduled = try {
                scheduler.scheduleExact(occurrence)
            } catch (_: SecurityException) {
                false
            }
            if (scheduled) {
                ScheduleOutcome.ScheduledExact(occurrence.occurrenceId)
            } else {
                offerClockHandoff(occurrence, displayLabel, "exact_alarm_dispatch_rejected")
            }
        }
        AlarmExecutionRoute.InexactLocalReminder -> {
            if (scheduler.scheduleReminder(occurrence)) {
                ScheduleOutcome.ScheduledReminder(occurrence.occurrenceId)
            } else {
                offerClockHandoff(occurrence, displayLabel, "reminder_dispatch_rejected")
            }
        }
        is AlarmExecutionRoute.ClockHandoffRequired -> {
            offerClockHandoff(occurrence, displayLabel, route.reason)
        }
    }

    private fun offerClockHandoff(
        occurrence: AlarmOccurrence,
        displayLabel: String?,
        reason: String
    ): ScheduleOutcome {
        val spec = buildClockHandoff(occurrence, displayLabel)
        return if (scheduler.presentClockHandoff(spec)) {
            ScheduleOutcome.ClockHandoffOffered(occurrence.occurrenceId, spec, reason)
        } else {
            ScheduleOutcome.ClockHandoffUnavailable(occurrence.occurrenceId, spec, reason)
        }
    }
}
