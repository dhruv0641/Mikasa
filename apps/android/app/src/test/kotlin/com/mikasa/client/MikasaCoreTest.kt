package com.mikasa.client

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime
import java.time.LocalTime
import java.util.UUID

class MikasaCoreTest {
    private val policy = ExcludedAppPolicy(
        explicitExcludedPackages = setOf("com.example.privatebank")
    )

    private val baseNowMs = TimezoneResolver.resolveLocalDateTimeToUtcMs(
        LocalDateTime.of(2026, 6, 1, 8, 0)
    )

    // --- PermissionState tests ---

    @Test
    fun mediaProjectionRequiresFreshConsentAndCannotReuseSessionId() {
        val verified = PermissionSnapshot().onPermissionsVerified(
            exactAlarmGranted = true,
            notificationsGranted = true,
            microphoneGranted = true,
            nowUtcMs = baseNowMs
        )

        val started = verified.startMediaProjection(
            freshConsentGranted = true,
            sessionId = "sess-1",
            targetPackage = "com.example.notes",
            isScreenLocked = false,
            isSecureSurface = false,
            isWorkProfile = false,
            nowUtcMs = baseNowMs + 1000L,
            excludedPolicy = policy
        )
        assertTrue(started.mediaProjection is MediaProjectionState.ActiveSession)

        val stopped = started.stopMediaProjection(CaptureStopReason.USER_STOP, baseNowMs + 2000L)
        assertEquals(MediaProjectionState.Inactive, stopped.mediaProjection)
        assertEquals(CaptureStopReason.USER_STOP, stopped.lastStopReason)

        val reused = stopped.startMediaProjection(
            freshConsentGranted = true,
            sessionId = "sess-1",
            targetPackage = "com.example.notes",
            isScreenLocked = false,
            isSecureSurface = false,
            isWorkProfile = false,
            nowUtcMs = baseNowMs + 3000L,
            excludedPolicy = policy
        )
        assertEquals(MediaProjectionState.Inactive, reused.mediaProjection)
        assertEquals(CaptureStopReason.PERMISSION_REVOKED, reused.lastStopReason)

        val fresh = reused.startMediaProjection(
            freshConsentGranted = true,
            sessionId = "sess-2",
            targetPackage = "com.example.notes",
            isScreenLocked = false,
            isSecureSurface = false,
            isWorkProfile = false,
            nowUtcMs = baseNowMs + 4000L,
            excludedPolicy = policy
        )
        assertEquals(
            MediaProjectionState.ActiveSession("sess-2", "com.example.notes", baseNowMs + 4000L),
            fresh.mediaProjection
        )
    }

    @Test
    fun mediaProjectionRejectsRebootLockConsentAndTargetChanges() {
        val unverified = PermissionSnapshot()
        val blockedReboot = unverified.startMediaProjection(
            freshConsentGranted = true,
            sessionId = "s-reboot",
            targetPackage = "com.example.notes",
            isScreenLocked = false,
            isSecureSurface = false,
            isWorkProfile = false,
            nowUtcMs = baseNowMs,
            excludedPolicy = policy
        )
        assertEquals(CaptureStopReason.REBOOT_UNVERIFIED, blockedReboot.lastStopReason)

        val verified = unverified.onPermissionsVerified(true, true, true, baseNowMs)
        val noConsent = verified.startMediaProjection(
            freshConsentGranted = false,
            sessionId = "s-no-consent",
            targetPackage = "com.example.notes",
            isScreenLocked = false,
            isSecureSurface = false,
            isWorkProfile = false,
            nowUtcMs = baseNowMs,
            excludedPolicy = policy
        )
        assertEquals(CaptureStopReason.PERMISSION_REVOKED, noConsent.lastStopReason)

        val locked = verified.startMediaProjection(
            freshConsentGranted = true,
            sessionId = "s-locked",
            targetPackage = "com.example.notes",
            isScreenLocked = true,
            isSecureSurface = false,
            isWorkProfile = false,
            nowUtcMs = baseNowMs,
            excludedPolicy = policy
        )
        assertEquals(CaptureStopReason.SCREEN_LOCKED, locked.lastStopReason)

        val active = verified.startMediaProjection(
            freshConsentGranted = true,
            sessionId = "s-live",
            targetPackage = "com.example.notes",
            isScreenLocked = false,
            isSecureSurface = false,
            isWorkProfile = false,
            nowUtcMs = baseNowMs,
            excludedPolicy = policy
        )
        assertEquals(
            CaptureStopReason.SCREEN_LOCKED,
            active.onScreenLocked(baseNowMs + 500L).lastStopReason
        )
        assertEquals(
            CaptureStopReason.UNKNOWN_WINDOW_FOREGROUND,
            active.onForegroundAppChanged(null, false, false, baseNowMs + 500L, policy).lastStopReason
        )
        assertEquals(
            CaptureStopReason.EXCLUDED_APP_FOREGROUND,
            active.onForegroundAppChanged("com.example.notes", true, false, baseNowMs + 500L, policy).lastStopReason
        )
        assertEquals(
            CaptureStopReason.TARGET_CHANGED,
            active.onForegroundAppChanged("com.example.docs", false, false, baseNowMs + 500L, policy).lastStopReason
        )
    }

    @Test
    fun excludedAppsPolicyBlocksBankingOtpAuthenticatorPasswordsAndWorkProfiles() {
        val blocked = listOf(
            "com.example.privatebank",
            "com.acme.banking.app",
            "in.npci.upi.pay",
            "com.google.android.apps.authenticator2",
            "org.example.otp.helper",
            "com.bitwarden.password",
            "com.agilebits.onepassword",
            "com.keepass.vault",
            null,
            "   "
        )
        blocked.forEach { pkg ->
            assertTrue("Expected excluded: $pkg", policy.isExcluded(pkg))
        }
        assertTrue(policy.isExcluded("com.example.notes", isSecureSurface = true))
        assertTrue(policy.isExcluded("com.example.notes", isWorkProfile = true))
        assertFalse(policy.isExcluded("com.example.notes"))

        val filtered = policy.filterAllowedPackages(
            setOf("*", "com.example.notes", "com.example.otp", "com.example.privatebank", " ")
        )
        assertEquals(setOf("com.example.notes"), filtered)
    }

    @Test
    fun accessibilityAndNotificationListenerExcludeUnsafeAppsAndHiddenPreviews() {
        val verified = PermissionSnapshot().onPermissionsVerified(true, true, true, baseNowMs)
        val configured = verified
            .setAccessibilitySelection(
                enabled = true,
                selectedPackages = setOf("*", "com.example.notes", "com.acme.wallet"),
                excludedPolicy = policy,
                nowUtcMs = baseNowMs
            )
            .setNotificationListenerSelection(
                enabled = true,
                selectedPackages = setOf("com.example.chat", "com.acme.2fa"),
                excludedPolicy = policy,
                nowUtcMs = baseNowMs
            )

        assertEquals(
            AccessibilityState.EnabledSelectedPackages(setOf("com.example.notes")),
            configured.accessibility
        )
        assertEquals(
            NotificationListenerState.EnabledSelectedPackages(setOf("com.example.chat")),
            configured.notificationListener
        )
        assertTrue(
            configured.shouldInspectNotification("com.example.chat", false, false, policy)
        )
        assertFalse(
            configured.shouldInspectNotification("com.example.chat", true, false, policy)
        )
        assertFalse(
            configured.shouldInspectNotification("com.example.chat", false, true, policy)
        )
        assertFalse(
            configured.shouldInspectNotification("com.example.other", false, false, policy)
        )
        assertFalse(
            configured.shouldInspectNotification("com.acme.2fa", false, false, policy)
        )

        val afterReboot = configured.onReboot(baseNowMs + 1000L)
        assertTrue(afterReboot.rebootVerificationPending)
        assertEquals(ExactAlarmState.DENIED_CLOCK_HANDOFF, afterReboot.exactAlarm)
        assertEquals(AccessibilityState.Disabled, afterReboot.accessibility)
        assertEquals(NotificationListenerState.Disabled, afterReboot.notificationListener)
        assertFalse(
            afterReboot.shouldInspectNotification("com.example.chat", false, false, policy)
        )
    }

    @Test
    fun emergencyStopRevokesCaptureAndRequiresAuthenticatedRestartWhilePreservingAlarms() {
        val store = InMemoryAlarmStore()
        val scheduler = FakeAlarmScheduler(exactGranted = true)
        val draftStore = InMemoryDraftStore()
        val alarmManager = OfflineAlarmManager(store, scheduler, draftStore)

        val occ = AlarmOccurrence(
            scheduleId = "wake",
            revision = 1,
            utcMs = baseNowMs + 3_600_000L,
            kind = ScheduleKind.EXACT_ALARM,
            labelRef = "ref-wake"
        )
        val scheduleOutcome = alarmManager.schedule(occ, baseNowMs, displayLabel = "Wake up")
        assertEquals(ScheduleOutcome.ScheduledExact(occ.occurrenceId), scheduleOutcome)

        val active = PermissionSnapshot()
            .onPermissionsVerified(true, true, true, baseNowMs)
            .setAccessibilitySelection(true, setOf("com.example.notes"), policy, baseNowMs)
            .setNotificationListenerSelection(true, setOf("com.example.chat"), policy, baseNowMs)
            .startMediaProjection(
                freshConsentGranted = true,
                sessionId = "s-stop",
                targetPackage = "com.example.notes",
                isScreenLocked = false,
                isSecureSurface = false,
                isWorkProfile = false,
                nowUtcMs = baseNowMs,
                excludedPolicy = policy
            )

        val stopped = active.onEmergencyStop(baseNowMs + 1000L)
        assertTrue(stopped.emergencyStopped)
        assertEquals(MediaProjectionState.Inactive, stopped.mediaProjection)
        assertEquals(MicrophoneState.DENIED_FOREGROUND_DISABLED, stopped.microphone)
        assertEquals(AccessibilityState.Disabled, stopped.accessibility)
        assertEquals(NotificationListenerState.Disabled, stopped.notificationListener)
        assertEquals(CaptureStopReason.EMERGENCY_STOP, stopped.lastStopReason)

        // Persisted alarm remains intact after emergency stop.
        assertEquals(occ, store.get(occ.occurrenceId))
        assertEquals(listOf(occ), store.listPending(baseNowMs + 1000L))

        // Unauthenticated restart must keep emergency stop active.
        assertTrue(stopped.onManualRestartAuthenticated(false, baseNowMs + 2000L).emergencyStopped)

        // Authenticated restart clears stop but leaves grants unverified until OS recheck.
        val restarted = stopped.onManualRestartAuthenticated(true, baseNowMs + 3000L)
        assertFalse(restarted.emergencyStopped)
        assertTrue(restarted.rebootVerificationPending)
        assertEquals(ExactAlarmState.DENIED_CLOCK_HANDOFF, restarted.exactAlarm)
        assertEquals(MicrophoneState.DENIED_FOREGROUND_DISABLED, restarted.microphone)
    }

    // --- OfflineAlarmManager tests ---

    @Test
    fun exactAlarmWithoutPermissionTriggersVisibleClockHandoffAndNeverDowngrades() {
        val store = InMemoryAlarmStore()
        val scheduler = FakeAlarmScheduler(exactGranted = false)
        val manager = OfflineAlarmManager(store, scheduler, InMemoryDraftStore())

        val targetUtc = TimezoneResolver.resolveLocalDateTimeToUtcMs(
            LocalDateTime.of(2026, 6, 1, 9, 45)
        )
        val occ = AlarmOccurrence(
            scheduleId = "meds",
            revision = 2,
            utcMs = targetUtc,
            kind = ScheduleKind.EXACT_ALARM,
            labelRef = "ref-meds"
        )
        assertEquals("meds:2:$targetUtc", occ.occurrenceId)

        val outcome = manager.schedule(occ, baseNowMs, displayLabel = "Medicine")
        assertTrue(outcome is ScheduleOutcome.ClockHandoffOffered)
        val handoff = outcome as ScheduleOutcome.ClockHandoffOffered
        assertEquals(ClockHandoffSpec.ACTION_SET_ALARM, handoff.spec.action)
        assertEquals(9, handoff.spec.hour)
        assertEquals(45, handoff.spec.minute)
        assertFalse(handoff.spec.skipUi)
        assertEquals("Medicine", handoff.spec.message)
        assertEquals(0, scheduler.exactScheduled.size)
        assertEquals(0, scheduler.reminderScheduled.size)
        assertEquals(1, scheduler.handoffs.size)

        // Routine reminder still uses inexact scheduling when exact is not requested.
        val reminder = AlarmOccurrence(
            scheduleId = "stretch",
            revision = 1,
            utcMs = targetUtc + 60_000L,
            kind = ScheduleKind.LOCAL_REMINDER,
            labelRef = "ref-stretch"
        )
        assertEquals(
            ScheduleOutcome.ScheduledReminder(reminder.occurrenceId),
            manager.schedule(reminder, baseNowMs)
        )
        assertEquals(listOf(reminder.occurrenceId), scheduler.reminderScheduled)

        // Routine reminder with userRequestedExact = true also requires Clock handoff.
        val exactReminder = AlarmOccurrence(
            scheduleId = "call",
            revision = 1,
            utcMs = targetUtc + 120_000L,
            kind = ScheduleKind.LOCAL_REMINDER,
            labelRef = "ref-call"
        )
        val exactReminderOutcome = manager.schedule(
            exactReminder,
            baseNowMs,
            userRequestedExact = true,
            displayLabel = "Call"
        )
        assertTrue(exactReminderOutcome is ScheduleOutcome.ClockHandoffOffered)
    }

    @Test
    fun occurrenceDeduplicationRejectionAndSecurityExceptionFallback() {
        val store = InMemoryAlarmStore()
        val scheduler = FakeAlarmScheduler(exactGranted = true, throwSecurityOnExact = true)
        val manager = OfflineAlarmManager(store, scheduler, InMemoryDraftStore())

        val futureUtc = baseNowMs + 600_000L
        val occ = AlarmOccurrence(
            scheduleId = "alarm1",
            revision = 1,
            utcMs = futureUtc,
            kind = ScheduleKind.EXACT_ALARM,
            labelRef = "ref-1"
        )
        val first = manager.schedule(occ, baseNowMs)
        assertTrue(first is ScheduleOutcome.ClockHandoffOffered)
        assertEquals(
            "exact_alarm_dispatch_rejected",
            (first as ScheduleOutcome.ClockHandoffOffered).reason
        )

        val duplicate = manager.schedule(occ, baseNowMs)
        assertEquals(ScheduleOutcome.DuplicateIgnored(occ.occurrenceId), duplicate)

        val expired = AlarmOccurrence(
            scheduleId = "old",
            revision = 1,
            utcMs = baseNowMs,
            kind = ScheduleKind.LOCAL_REMINDER,
            labelRef = "ref-old"
        )
        assertEquals(
            ScheduleOutcome.ExpiredRejected(expired.occurrenceId),
            manager.schedule(expired, baseNowMs)
        )

        val disabled = AlarmOccurrence(
            scheduleId = "off",
            revision = 1,
            utcMs = futureUtc,
            kind = ScheduleKind.LOCAL_REMINDER,
            labelRef = "ref-off",
            enabled = false
        )
        assertEquals(
            ScheduleOutcome.DisabledRejected(disabled.occurrenceId),
            manager.schedule(disabled, baseNowMs)
        )

        assertThrows(IllegalArgumentException::class.java) {
            AlarmOccurrence("bad:id", 1, futureUtc, kind = ScheduleKind.EXACT_ALARM, labelRef = "r")
        }
        assertThrows(IllegalArgumentException::class.java) {
            ClockHandoffSpec(hour = 8, minute = 0, message = "x", skipUi = true, occurrenceId = "a:1:1")
        }
    }

    @Test
    fun rebootRescheduleSeparatesExactRemindersHandoffsAndExpired() {
        val store = InMemoryAlarmStore()
        val scheduler = FakeAlarmScheduler(exactGranted = false)
        val manager = OfflineAlarmManager(store, scheduler, InMemoryDraftStore())

        val exactFuture = AlarmOccurrence("e1", 1, baseNowMs + 60_000L, kind = ScheduleKind.EXACT_ALARM, labelRef = "r1")
        val reminderFuture = AlarmOccurrence("r1", 1, baseNowMs + 120_000L, kind = ScheduleKind.LOCAL_REMINDER, labelRef = "r2")
        val exactExpired = AlarmOccurrence("e2", 1, baseNowMs - 1_000L, kind = ScheduleKind.EXACT_ALARM, labelRef = "r3")
        store.putIfAbsent(exactFuture)
        store.putIfAbsent(reminderFuture)
        store.putIfAbsent(exactExpired)

        val report = manager.rescheduleAfterReboot(baseNowMs)
        assertFalse(report.exactAlarmGranted)
        assertEquals(emptyList<String>(), report.rescheduledExact)
        assertEquals(listOf(reminderFuture.occurrenceId), report.rescheduledReminder)
        assertEquals(listOf(exactFuture.occurrenceId), report.clockHandoffRequired)
        assertEquals(listOf(exactExpired.occurrenceId), report.expiredSkipped)

        val nextMorning = TimezoneResolver.resolveNextOccurrenceUtcMs(LocalTime.of(7, 30), baseNowMs)
        val resolved = TimezoneResolver.resolveUtcMsToLocalDateTime(nextMorning)
        assertEquals(2026, resolved.year)
        assertEquals(6, resolved.monthValue)
        assertEquals(2, resolved.dayOfMonth)
        assertEquals(7, resolved.hour)
        assertEquals(30, resolved.minute)
    }

    // --- MikasaApiClient tests ---

    @Test
    fun apiClientEnforcesHttpsApprovedHostUuidsSha256AndFailsClosed() {
        val defaultCfg = EndpointConfig()
        assertEquals("https://device.invalid/v1", defaultCfg.baseUrl)
        assertEquals("device.invalid", defaultCfg.approvedHost)

        assertThrows(IllegalArgumentException::class.java) {
            EndpointConfig("http://device.invalid/v1", "device.invalid")
        }
        assertThrows(IllegalArgumentException::class.java) {
            EndpointConfig("https://other.invalid/v1", "device.invalid")
        }

        val id1 = UUID.randomUUID().toString()
        val id2 = UUID.randomUUID().toString()
        val digest = "a".repeat(64)

        val req = QueueTaskRequest(target = id1, op = TaskOp.ALARM_SET, argsRef = id2, deadlineMs = 5000L)
        assertEquals(TaskOp.ALARM_SET, TaskOp.fromWire("alarm.set"))
        assertEquals(TaskState.UNKNOWN, TaskState.fromWire("unknown"))
        assertEquals(ApprovalDecision.APPROVE, ApprovalDecision.fromWire("approve"))
        assertEquals(EventKind.EFFECT_UNKNOWN, EventKind.fromWire("effect.unknown"))
        assertEquals(EventCode.UNCERTAIN, EventCode.fromWire("uncertain"))

        val approval = ApprovalRequest(ApprovalDecision.APPROVE, digest, id1)
        assertEquals(digest, approval.digest)
        assertThrows(IllegalArgumentException::class.java) {
            ApprovalRequest(ApprovalDecision.APPROVE, "A".repeat(64), id1)
        }
        assertThrows(IllegalArgumentException::class.java) {
            QueueTaskRequest(target = "not-a-uuid", op = TaskOp.ALARM_SET, argsRef = id2, deadlineMs = 1L)
        }

        val env = EventEnvelope(
            id = id1,
            task = id2,
            seq = 1L,
            origin = id1,
            kind = EventKind.TASK_ACCEPTED,
            timeMs = 0L,
            code = EventCode.OK,
            policyVersion = 1
        )
        assertEquals(1, env.v)

        val client = UnconfiguredMikasaApiClient()
        assertTrue(client.queueTask(id1, req) is ApiResult.OfflineOrTransportError)
        assertTrue(client.getTask(id1) is ApiResult.OfflineOrTransportError)
        assertTrue(client.cancelTask(id1) is ApiResult.OfflineOrTransportError)
        assertTrue(client.decideApproval(id1, approval) is ApiResult.OfflineOrTransportError)
        assertTrue(client.triggerEmergencyStop() is ApiResult.OfflineOrTransportError)
        assertThrows(IllegalArgumentException::class.java) {
            client.getTask("bad-id")
        }
    }

    // --- Component handler / runtime controller tests ---

    @Test
    fun bootCompletedHandlerDegradesPermissionsAndSafelySkipsUnconfiguredOrLockedStore() {
        val verified = PermissionSnapshot()
            .onPermissionsVerified(true, true, true, baseNowMs)
            .setAccessibilitySelection(true, setOf("com.example.notes"), policy, baseNowMs)

        // Unknown action is ignored without modifying snapshot.
        val ignored = BootCompletedHandler.handle(
            action = "com.evil.SPOOF",
            currentSnapshot = verified,
            nowUtcMs = baseNowMs + 100L
        )
        assertFalse(ignored.handled)
        assertFalse(ignored.snapshot.rebootVerificationPending)

        // Locked boot degrades permissions and never invokes CE alarm store.
        val store = InMemoryAlarmStore()
        val scheduler = FakeAlarmScheduler(exactGranted = false)
        val manager = OfflineAlarmManager(store, scheduler, InMemoryDraftStore())
        val occ = AlarmOccurrence("b1", 1, baseNowMs + 60_000L, kind = ScheduleKind.LOCAL_REMINDER, labelRef = "r1")
        store.putIfAbsent(occ)

        val locked = BootCompletedHandler.handle(
            action = BootCompletedHandler.ACTION_LOCKED_BOOT_COMPLETED,
            currentSnapshot = verified,
            nowUtcMs = baseNowMs + 200L,
            alarmManager = manager
        )
        assertTrue(locked.handled)
        assertTrue(locked.snapshot.rebootVerificationPending)
        assertEquals(AccessibilityState.Disabled, locked.snapshot.accessibility)
        assertEquals(null, locked.rescheduleReport)
        assertEquals(0, scheduler.reminderScheduled.size)

        // Normal boot with null store degrades safely without throwing.
        val unconfigured = BootCompletedHandler.handle(
            action = BootCompletedHandler.ACTION_BOOT_COMPLETED,
            currentSnapshot = verified,
            nowUtcMs = baseNowMs + 300L,
            alarmManager = null
        )
        assertTrue(unconfigured.handled)
        assertTrue(unconfigured.snapshot.rebootVerificationPending)
        assertEquals(null, unconfigured.error)

        // Normal boot with wired store invokes rescheduleAfterReboot.
        val wired = BootCompletedHandler.handle(
            action = BootCompletedHandler.ACTION_BOOT_COMPLETED,
            currentSnapshot = verified,
            nowUtcMs = baseNowMs + 400L,
            alarmManager = manager
        )
        assertTrue(wired.handled)
        assertEquals(listOf(occ.occurrenceId), wired.rescheduleReport?.rescheduledReminder)

        // Throwing store is captured in error field instead of crashing receiver.
        val failingManager = OfflineAlarmManager(
            store = object : AlarmOccurrenceStore {
                override fun putIfAbsent(occurrence: AlarmOccurrence) = false
                override fun get(occurrenceId: String): AlarmOccurrence? = null
                override fun listPending(nowUtcMs: Long): List<AlarmOccurrence> {
                    throw IllegalStateException("store locked")
                }
                override fun markCancelled(occurrenceId: String) = Unit
            },
            scheduler = scheduler,
            noteDraftStore = InMemoryDraftStore()
        )
        val failed = BootCompletedHandler.handle(
            action = BootCompletedHandler.ACTION_BOOT_COMPLETED,
            currentSnapshot = verified,
            nowUtcMs = baseNowMs + 500L,
            alarmManager = failingManager
        )
        assertTrue(failed.handled)
        assertTrue(failed.snapshot.rebootVerificationPending)
        assertEquals("IllegalStateException", failed.error)
    }

    @Test
    fun alarmTriggerHandlerValidatesFormatAndDeduplicatesOccurrences() {
        val handler = AlarmTriggerHandler()
        var notifications = 0
        val occId = "wake:1:${baseNowMs + 60_000L}"

        val badAction = handler.handle("other.action", occId) { notifications++; true }
        assertEquals(AlarmTriggerResult.Rejected("unexpected_action"), badAction)

        listOf(null, "", "bad", "a:0:123", "a:1:0", " :1:123", "a:1:2:3").forEach { bad ->
            val res = handler.handle(AlarmTriggerReceiver.ACTION_ALARM_TRIGGERED, bad) {
                notifications++
                true
            }
            assertEquals("Expected rejected for '$bad'", AlarmTriggerResult.Rejected("invalid_occurrence_id"), res)
        }
        assertEquals(0, notifications)

        val first = handler.handle(AlarmTriggerReceiver.ACTION_ALARM_TRIGGERED, occId) {
            notifications++
            true
        }
        assertEquals(AlarmTriggerResult.Fired(occId, true), first)
        assertEquals(1, notifications)

        val duplicate = handler.handle(AlarmTriggerReceiver.ACTION_ALARM_TRIGGERED, occId) {
            notifications++
            true
        }
        assertEquals(AlarmTriggerResult.DuplicateIgnored(occId), duplicate)
        assertEquals(1, notifications)
    }

    @Test
    fun runtimeControllerEmergencyStopPreservesLocalAlarms() {
        val store = InMemoryAlarmStore()
        val scheduler = FakeAlarmScheduler(exactGranted = true)
        val manager = OfflineAlarmManager(store, scheduler, InMemoryDraftStore())
        val occ = AlarmOccurrence("keep", 1, baseNowMs + 120_000L, kind = ScheduleKind.EXACT_ALARM, labelRef = "r1")
        manager.schedule(occ, baseNowMs)

        val controller = MikasaRuntimeController(
            initialSnapshot = PermissionSnapshot().onPermissionsVerified(true, true, true, baseNowMs),
            alarmManagerProvider = { manager },
            nowProvider = { baseNowMs + 1000L }
        )
        val stopped = controller.emergencyStop()
        assertTrue(stopped.emergencyStopped)
        assertEquals(MicrophoneState.DENIED_FOREGROUND_DISABLED, stopped.microphone)
        assertEquals(listOf(occ), store.listPending(baseNowMs + 1000L))
    }

    // --- Minimal in-memory test fakes ---

    private class InMemoryAlarmStore : AlarmOccurrenceStore {
        private val items = linkedMapOf<String, AlarmOccurrence>()

        override fun putIfAbsent(occurrence: AlarmOccurrence): Boolean {
            if (occurrence.occurrenceId in items) return false
            items[occurrence.occurrenceId] = occurrence
            return true
        }

        override fun get(occurrenceId: String): AlarmOccurrence? = items[occurrenceId]

        override fun listPending(nowUtcMs: Long): List<AlarmOccurrence> = items.values.toList()

        override fun markCancelled(occurrenceId: String) {
            items.remove(occurrenceId)
        }
    }

    private class InMemoryDraftStore : OfflineNoteDraftStore {
        private val items = linkedMapOf<String, OfflineNoteDraft>()
        override fun saveDraft(draft: OfflineNoteDraft) { items[draft.draftId] = draft }
        override fun getDraft(draftId: String): OfflineNoteDraft? = items[draftId]
        override fun listUnsynced(): List<OfflineNoteDraft> = items.values.filter { !it.synced }
        override fun deleteDraft(draftId: String): Boolean = items.remove(draftId) != null
    }

    private class FakeAlarmScheduler(
        private val exactGranted: Boolean,
        private val throwSecurityOnExact: Boolean = false
    ) : AlarmPlatformScheduler {
        val exactScheduled = mutableListOf<String>()
        val reminderScheduled = mutableListOf<String>()
        val handoffs = mutableListOf<ClockHandoffSpec>()

        override fun canScheduleExactAlarms(): Boolean = exactGranted

        override fun scheduleExact(occurrence: AlarmOccurrence): Boolean {
            if (throwSecurityOnExact) throw SecurityException("exact alarm revoked")
            exactScheduled += occurrence.occurrenceId
            return true
        }

        override fun scheduleReminder(occurrence: AlarmOccurrence): Boolean {
            reminderScheduled += occurrence.occurrenceId
            return true
        }

        override fun cancel(occurrenceId: String) {
            exactScheduled.remove(occurrenceId)
            reminderScheduled.remove(occurrenceId)
        }

        override fun presentClockHandoff(spec: ClockHandoffSpec): Boolean {
            handoffs += spec
            return true
        }
    }
}
