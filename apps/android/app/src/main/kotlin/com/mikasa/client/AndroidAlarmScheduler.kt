package com.mikasa.client

import android.app.Activity
import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.AlarmClock
import java.time.ZoneId
import java.util.Base64

/**
 * Minimal string key-value storage abstraction so persistent alarm and dedup stores
 * remain deterministic and unit-testable on the JVM without Android Context.
 */
interface AlarmKeyValueStore {
    fun getString(key: String): String?
    fun getAll(): Map<String, String>
    fun putString(key: String, value: String)
    fun remove(key: String)
}

/**
 * SharedPreferences-backed key-value store using credential-encrypted (CE) private storage
 * (`Context.MODE_PRIVATE`). Deliberately avoids `createDeviceProtectedStorageContext()`
 * so alarm labels/metadata stay locked behind user authentication during Direct Boot.
 * BootCompletedHandler skips rescheduling on `ACTION_LOCKED_BOOT_COMPLETED` and runs only
 * after unlock on `ACTION_BOOT_COMPLETED`.
 *
 * Uses synchronous `commit()` so alarm metadata and dedup records survive process death
 * immediately after BroadcastReceiver completion.
 */
class SharedPreferencesKeyValueStore(
    context: Context,
    prefsName: String
) : AlarmKeyValueStore {
    private val prefs = context.applicationContext.getSharedPreferences(prefsName, Context.MODE_PRIVATE)

    override fun getString(key: String): String? = prefs.getString(key, null)

    override fun getAll(): Map<String, String> = prefs.all.mapNotNull { (k, v) ->
        (v as? String)?.let { k to it }
    }.toMap()

    override fun putString(key: String, value: String) {
        prefs.edit().putString(key, value).commit()
    }

    override fun remove(key: String) {
        prefs.edit().remove(key).commit()
    }
}

/**
 * Minimal persistent occurrence store for `OfflineAlarmManager`.
 * Serializes non-sensitive metadata (`scheduleId`, `revision`, `utcMs`, `timezoneId`,
 * `kind`, `labelRef`, `enabled`) with URL-safe Base64 fields so arbitrary labels cannot
 * corrupt delimiters.
 */
class PersistedAlarmOccurrenceStore(
    private val kv: AlarmKeyValueStore
) : AlarmOccurrenceStore {
    @Synchronized
    override fun putIfAbsent(occurrence: AlarmOccurrence): Boolean {
        val key = occurrence.occurrenceId
        if (kv.getString(key) != null) return false
        kv.putString(key, encode(occurrence))
        return true
    }

    @Synchronized
    override fun get(occurrenceId: String): AlarmOccurrence? =
        kv.getString(occurrenceId)?.let(::decode)

    @Synchronized
    override fun listPending(nowUtcMs: Long): List<AlarmOccurrence> =
        kv.getAll().values.mapNotNull(::decode)

    @Synchronized
    override fun markCancelled(occurrenceId: String) {
        kv.remove(occurrenceId)
    }

    @Synchronized
    fun count(): Int = kv.getAll().size

    companion object {
        private const val FORMAT_VERSION = "v1"
        private const val SEP = "|"
        private val ENCODER = Base64.getUrlEncoder().withoutPadding()
        private val DECODER = Base64.getUrlDecoder()

        fun encode(occ: AlarmOccurrence): String {
            val scheduleId = ENCODER.encodeToString(occ.scheduleId.toByteArray(Charsets.UTF_8))
            val timezoneId = ENCODER.encodeToString(occ.timezoneId.toByteArray(Charsets.UTF_8))
            val labelRef = ENCODER.encodeToString(occ.labelRef.toByteArray(Charsets.UTF_8))
            return listOf(
                FORMAT_VERSION,
                scheduleId,
                occ.revision.toString(),
                occ.utcMs.toString(),
                timezoneId,
                occ.kind.name,
                labelRef,
                occ.enabled.toString()
            ).joinToString(SEP)
        }

        fun decode(raw: String): AlarmOccurrence? {
            val parts = raw.split(SEP)
            if (parts.size != 8 || parts[0] != FORMAT_VERSION) return null
            return try {
                val scheduleId = String(DECODER.decode(parts[1]), Charsets.UTF_8)
                val revision = parts[2].toInt()
                val utcMs = parts[3].toLong()
                val timezoneId = String(DECODER.decode(parts[4]), Charsets.UTF_8)
                val kind = ScheduleKind.valueOf(parts[5])
                val labelRef = String(DECODER.decode(parts[6]), Charsets.UTF_8)
                val enabled = parts[7].toBooleanStrictOrNull() ?: return null
                AlarmOccurrence(
                    scheduleId = scheduleId,
                    revision = revision,
                    utcMs = utcMs,
                    timezoneId = timezoneId,
                    kind = kind,
                    labelRef = labelRef,
                    enabled = enabled
                )
            } catch (_: IllegalArgumentException) {
                null
            }
        }
    }
}

/**
 * Persistent fired-occurrence deduplication store preserving FIFO insertion order
 * via a newline-delimited value (avoiding unordered `StringSet`).
 */
class PersistedDedupStore(
    private val kv: AlarmKeyValueStore,
    private val key: String = KEY_FIRED_IDS
) : DedupPersistenceStore {
    @Synchronized
    override fun loadIds(): List<String> {
        val raw = kv.getString(key) ?: return emptyList()
        if (raw.isBlank()) return emptyList()
        return raw.split('\n').filter { it.isNotBlank() }
    }

    @Synchronized
    override fun saveIds(ids: List<String>) {
        kv.putString(key, ids.joinToString("\n"))
    }

    companion object {
        const val KEY_FIRED_IDS: String = "fired_occurrence_ids"
    }
}

/**
 * Pure-Kotlin helper deciding whether exact alarm permission gating applies on a given API level.
 */
object ExactAlarmPolicy {
    const val API_S: Int = 31

    fun canScheduleExact(sdkInt: Int, osReportsCanSchedule: Boolean): Boolean =
        if (sdkInt >= API_S) osReportsCanSchedule else true
}

/**
 * Real Android `AlarmManager` adapter implementing [AlarmPlatformScheduler].
 *
 * - Never declares or relies on `USE_EXACT_ALARM`.
 * - Uses `setExactAndAllowWhileIdle` only when `canScheduleExactAlarms()` returns true on API 31+.
 * - When exact alarm permission is denied or rejected, falls back to an explicit user-visible
 *   `AlarmClock.ACTION_SET_ALARM` handoff (`EXTRA_SKIP_UI = false`), preferring
 *   `com.oneplus.deskclock` when present and otherwise using the system default handler.
 */
class AndroidAlarmScheduler(
    private val context: Context
) : AlarmPlatformScheduler {
    private val alarmManager: AlarmManager? = context.getSystemService(AlarmManager::class.java)

    override fun canScheduleExactAlarms(): Boolean {
        val manager = alarmManager ?: return false
        val osGranted = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            manager.canScheduleExactAlarms()
        } else {
            true
        }
        return ExactAlarmPolicy.canScheduleExact(Build.VERSION.SDK_INT, osGranted)
    }

    override fun scheduleExact(occurrence: AlarmOccurrence): Boolean {
        val manager = alarmManager ?: return false
        if (!canScheduleExactAlarms()) return false
        val pendingIntent = buildTriggerPendingIntent(
            occurrenceId = occurrence.occurrenceId,
            flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        ) ?: return false
        return try {
            manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, occurrence.utcMs, pendingIntent)
            true
        } catch (_: SecurityException) {
            false
        }
    }

    override fun scheduleReminder(occurrence: AlarmOccurrence): Boolean {
        val manager = alarmManager ?: return false
        val pendingIntent = buildTriggerPendingIntent(
            occurrenceId = occurrence.occurrenceId,
            flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        ) ?: return false
        return try {
            manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, occurrence.utcMs, pendingIntent)
            true
        } catch (_: RuntimeException) {
            false
        }
    }

    override fun cancel(occurrenceId: String) {
        val manager = alarmManager ?: return
        val pendingIntent = buildTriggerPendingIntent(
            occurrenceId = occurrenceId,
            flags = PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE
        ) ?: return
        manager.cancel(pendingIntent)
        pendingIntent.cancel()
    }

    override fun presentClockHandoff(spec: ClockHandoffSpec): Boolean {
        val intent = buildClockHandoffIntent(spec)
        if (context !is Activity) {
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        val pm = context.packageManager
        // Prefer OnePlus Clock explicitly when installed and resolvable; otherwise use system default.
        intent.setPackage(ONEPLUS_CLOCK_PACKAGE)
        if (intent.resolveActivity(pm) == null) {
            intent.setPackage(null)
            if (intent.resolveActivity(pm) == null) {
                return false
            }
        }
        return try {
            context.startActivity(intent)
            true
        } catch (_: RuntimeException) {
            false
        }
    }

    private fun buildTriggerPendingIntent(occurrenceId: String, flags: Int): PendingIntent? {
        val intent = Intent(context, AlarmTriggerReceiver::class.java).apply {
            action = AlarmTriggerReceiver.ACTION_ALARM_TRIGGERED
            data = Uri.parse("mikasa://alarm/${Uri.encode(occurrenceId)}")
            putExtra(AlarmTriggerReceiver.EXTRA_OCCURRENCE_ID, occurrenceId)
        }
        return PendingIntent.getBroadcast(context, occurrenceId.hashCode(), intent, flags)
    }

    companion object {
        const val ONEPLUS_CLOCK_PACKAGE: String = "com.oneplus.deskclock"
        const val PREFS_ALARMS: String = "mikasa_offline_alarms"
        const val PREFS_DEDUP: String = "mikasa_alarm_dedup"

        fun buildClockHandoffIntent(spec: ClockHandoffSpec): Intent =
            Intent(AlarmClock.ACTION_SET_ALARM).apply {
                putExtra(AlarmClock.EXTRA_HOUR, spec.hour)
                putExtra(AlarmClock.EXTRA_MINUTES, spec.minute)
                // Always keep Clock UI visible so the user explicitly confirms the alarm.
                putExtra(AlarmClock.EXTRA_SKIP_UI, false)
                if (!spec.message.isNullOrBlank()) {
                    putExtra(AlarmClock.EXTRA_MESSAGE, spec.message)
                }
            }

        /**
         * Helper for owner-authorized offline smoke testing on the OnePlus 12.
         * Schedules an `EXACT_ALARM` [seconds] from now (falling back to visible Clock
         * handoff if `SCHEDULE_EXACT_ALARM` is not granted).
         */
        fun scheduleTestAlarmInSeconds(
            context: Context,
            seconds: Int,
            label: String = "MIKASA test alarm",
            nowUtcMs: Long = System.currentTimeMillis()
        ): ScheduleOutcome {
            require(seconds >= 1) { "seconds must be >= 1" }
            val manager = MikasaRuntimeState.alarmManager(context)
            val triggerUtcMs = nowUtcMs + seconds * 1000L
            val occurrence = AlarmOccurrence(
                scheduleId = "smoke-test",
                revision = 1,
                utcMs = triggerUtcMs,
                timezoneId = ZoneId.systemDefault().id,
                kind = ScheduleKind.EXACT_ALARM,
                labelRef = label.ifBlank { "MIKASA test alarm" }
            )
            return manager.schedule(
                occurrence = occurrence,
                nowUtcMs = nowUtcMs,
                displayLabel = occurrence.labelRef
            )
        }
    }
}
