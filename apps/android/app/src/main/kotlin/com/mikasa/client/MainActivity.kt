package com.mikasa.client

import android.Manifest
import android.app.Activity
import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.time.Instant
import java.time.ZoneId

data class EmergencyStopState(
    val emergencyStopped: Boolean,
    val lastStopReason: CaptureStopReason?
)

/**
 * Persists offline emergency-stop state in CE storage (`MODE_PRIVATE`, synchronous `commit()`)
 * so process death or force-stop never silently clears an active stop.
 */
class PersistedEmergencyStopStore(
    private val kv: AlarmKeyValueStore
) {
    fun load(): EmergencyStopState? {
        val rawStopped = kv.getString(KEY_STOPPED) ?: return null
        val stopped = rawStopped.toBooleanStrictOrNull() ?: return null
        val reason = kv.getString(KEY_REASON)?.let { name ->
            runCatching { CaptureStopReason.valueOf(name) }.getOrNull()
        }
        return EmergencyStopState(stopped, reason)
    }

    fun save(emergencyStopped: Boolean, lastStopReason: CaptureStopReason?) {
        kv.putString(KEY_STOPPED, emergencyStopped.toString())
        if (lastStopReason != null) {
            kv.putString(KEY_REASON, lastStopReason.name)
        } else {
            kv.remove(KEY_REASON)
        }
    }

    companion object {
        const val PREFS_RUNTIME_STATE: String = "mikasa_runtime_state"
        private const val KEY_STOPPED = "emergency_stopped"
        private const val KEY_REASON = "last_stop_reason"
    }
}

/**
 * Minimal in-process state controller bridging Activity and Receivers without AndroidX bloat.
 * Alarm occurrences, trigger deduplication, and emergency-stop state use CE SharedPreferences
 * via [MikasaRuntimeState].
 * shortcut: non-stop runtime permission snapshot is in-memory and re-verified on resume/boot.
 */
class MikasaRuntimeController(
    initialSnapshot: PermissionSnapshot = PermissionSnapshot(),
    val triggerHandler: AlarmTriggerHandler = AlarmTriggerHandler(),
    private val alarmManagerProvider: () -> OfflineAlarmManager? = { null },
    private val nowProvider: () -> Long = System::currentTimeMillis,
    private var emergencyStopStore: PersistedEmergencyStopStore? = null
) {
    @Volatile
    private var snapshot: PermissionSnapshot = initialSnapshot

    init {
        emergencyStopStore?.let(::restoreEmergencyStopFrom)
    }

    @Synchronized
    fun attachEmergencyStopStore(store: PersistedEmergencyStopStore) {
        if (emergencyStopStore === store) return
        emergencyStopStore = store
        restoreEmergencyStopFrom(store)
    }

    private fun restoreEmergencyStopFrom(store: PersistedEmergencyStopStore) {
        val persisted = store.load()
        if (persisted?.emergencyStopped == true) {
            snapshot = snapshot.copy(
                emergencyStopped = true,
                lastStopReason = persisted.lastStopReason
                    ?: snapshot.lastStopReason
                    ?: CaptureStopReason.EMERGENCY_STOP
            )
        } else if (snapshot.emergencyStopped) {
            store.save(true, snapshot.lastStopReason)
        }
    }

    private fun persistIfEmergencyStateChanged(
        previous: PermissionSnapshot,
        updated: PermissionSnapshot
    ) {
        if (previous.emergencyStopped != updated.emergencyStopped ||
            (updated.emergencyStopped && previous.lastStopReason != updated.lastStopReason)
        ) {
            val persistedReason = if (updated.emergencyStopped) updated.lastStopReason else null
            emergencyStopStore?.save(updated.emergencyStopped, persistedReason)
        }
    }

    @Synchronized
    fun currentSnapshot(): PermissionSnapshot = snapshot

    @Synchronized
    fun updateSnapshot(updated: PermissionSnapshot): PermissionSnapshot {
        val previous = snapshot
        snapshot = updated
        persistIfEmergencyStateChanged(previous, updated)
        return snapshot
    }

    @Synchronized
    fun verifyPermissions(
        exactAlarmGranted: Boolean,
        notificationsGranted: Boolean,
        microphoneGranted: Boolean
    ): PermissionSnapshot {
        val previous = snapshot
        val updated = snapshot.onPermissionsVerified(
            exactAlarmGranted = exactAlarmGranted,
            notificationsGranted = notificationsGranted,
            microphoneGranted = microphoneGranted,
            nowUtcMs = nowProvider()
        )
        snapshot = updated
        persistIfEmergencyStateChanged(previous, updated)
        return snapshot
    }

    @Synchronized
    fun emergencyStop(): PermissionSnapshot {
        val previous = snapshot
        val updated = snapshot.onEmergencyStop(nowProvider())
        snapshot = updated
        persistIfEmergencyStateChanged(previous, updated)
        return snapshot
    }

    /**
     * Clears persisted emergency stop only after owner authentication succeeds.
     * Always fails closed when [authenticatedByOwner] is false.
     * Leaves mic/notification/exact-alarm states ungranted until re-verified.
     */
    @Synchronized
    fun manualResume(authenticatedByOwner: Boolean): Boolean {
        if (!authenticatedByOwner) {
            return false
        }
        val previous = snapshot
        val updated = snapshot.onManualRestartAuthenticated(
            ownerVerified = true,
            nowUtcMs = nowProvider()
        )
        snapshot = updated
        persistIfEmergencyStateChanged(previous, updated)
        return !snapshot.emergencyStopped
    }

    @Synchronized
    fun handleBoot(action: String?): BootHandlingResult {
        val previous = snapshot
        val result = BootCompletedHandler.handle(
            action = action,
            currentSnapshot = snapshot,
            nowUtcMs = nowProvider(),
            alarmManager = alarmManagerProvider()
        )
        snapshot = result.snapshot
        persistIfEmergencyStateChanged(previous, result.snapshot)
        return result
    }
}

/**
 * shortcut: in-memory draft store placeholder until encrypted SQLCipher draft storage is added.
 */
private object NoOpOfflineNoteDraftStore : OfflineNoteDraftStore {
    override fun saveDraft(draft: OfflineNoteDraft) = Unit
    override fun getDraft(draftId: String): OfflineNoteDraft? = null
    override fun listUnsynced(): List<OfflineNoteDraft> = emptyList()
    override fun deleteDraft(draftId: String): Boolean = false
}

internal object MikasaRuntimeState {
    val controller: MikasaRuntimeController = MikasaRuntimeController()
    val keystoreProvider: AndroidKeystoreProvider = AndroidKeystoreProvider()

    @Volatile
    private var initialized: Boolean = false

    @Volatile
    private var cachedDedupHandler: AlarmTriggerHandler? = null

    /**
     * Loads persisted CE emergency-stop state before any Activity or Receiver reads/writes state.
     * Must only be called when credential-encrypted storage is unlocked (never on LOCKED_BOOT_COMPLETED).
     */
    fun ensureInitialized(context: Context) {
        if (initialized) return
        synchronized(this) {
            if (initialized) return
            val stopStore = PersistedEmergencyStopStore(
                SharedPreferencesKeyValueStore(
                    context.applicationContext,
                    PersistedEmergencyStopStore.PREFS_RUNTIME_STATE
                )
            )
            controller.attachEmergencyStopStore(stopStore)
            initialized = true
        }
    }

    fun alarmStore(context: Context): PersistedAlarmOccurrenceStore =
        PersistedAlarmOccurrenceStore(
            SharedPreferencesKeyValueStore(context.applicationContext, AndroidAlarmScheduler.PREFS_ALARMS)
        )

    fun alarmManager(context: Context): OfflineAlarmManager =
        OfflineAlarmManager(
            store = alarmStore(context),
            scheduler = AndroidAlarmScheduler(context.applicationContext),
            noteDraftStore = NoOpOfflineNoteDraftStore
        )

    fun persistentTriggerHandler(context: Context): AlarmTriggerHandler {
        cachedDedupHandler?.let { return it }
        return synchronized(this) {
            cachedDedupHandler ?: AlarmTriggerHandler(
                dedup = OccurrenceDedupRegistry(
                    backingStore = PersistedDedupStore(
                        SharedPreferencesKeyValueStore(
                            context.applicationContext,
                            AndroidAlarmScheduler.PREFS_DEDUP
                        )
                    )
                )
            ).also { cachedDedupHandler = it }
        }
    }
}

/**
 * Minimal launcher Activity using pure framework views (no Compose/AndroidX).
 * Shows live read-only device/permission/Keystore status and provides explicit user-initiated
 * actions with zero network access and zero background capture.
 */
class MainActivity : Activity() {
    private lateinit var statusView: TextView
    private lateinit var feedbackView: TextView
    private lateinit var resumeButton: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        MikasaRuntimeState.ensureInitialized(this)

        val padding = (20 * resources.displayMetrics.density).toInt()
        val gap = (10 * resources.displayMetrics.density).toInt()

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(padding, padding, padding, padding)
        }

        val titleView = TextView(this).apply {
            text = "MIKASA"
            textSize = 24f
        }
        val subtitleView = TextView(this).apply {
            text = "Offline integration slice — no network, no background capture"
            textSize = 14f
            setPadding(0, gap / 2, 0, gap)
        }
        statusView = TextView(this).apply {
            textSize = 13f
            setPadding(0, 0, 0, gap)
        }

        val keyButton = makeButton("Generate / Check Device Key", gap) {
            handleDeviceKeyAction()
        }
        val permsButton = makeButton("Request Mic / Notification Permissions", gap) {
            requestMissingRuntimePermissions()
        }
        val alarmButton = makeButton("Test Offline Alarm (Clock Handoff)", gap) {
            launchClockHandoffTest()
        }
        val stopButton = makeButton("Emergency Stop (Offline)", gap) {
            MikasaRuntimeState.controller.emergencyStop()
            feedbackView.text = "Emergency stop active locally. Existing alarms preserved."
            refreshStatus()
        }
        resumeButton = makeButton("Authenticated Manual Resume", gap) {
            launchAuthenticatedManualResume()
        }

        feedbackView = TextView(this).apply {
            text = "Ready. Actions require explicit tap; local alarms survive emergency stop."
            textSize = 13f
            setPadding(0, gap, 0, 0)
        }

        container.addView(titleView)
        container.addView(subtitleView)
        container.addView(statusView)
        container.addView(keyButton)
        container.addView(permsButton)
        container.addView(alarmButton)
        container.addView(stopButton)
        container.addView(resumeButton)
        container.addView(feedbackView)

        setContentView(ScrollView(this).apply { addView(container) })
        refreshStatus()
    }

    override fun onResume() {
        super.onResume()
        refreshStatus()
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_RUNTIME_PERMISSIONS) {
            val summary = permissions.indices.joinToString(", ") { i ->
                val granted = grantResults.getOrNull(i) == PackageManager.PERMISSION_GRANTED
                "${permissions[i].substringAfterLast('.')}=${if (granted) "granted" else "denied"}"
            }
            feedbackView.text = if (summary.isBlank()) {
                "Permission prompt dismissed."
            } else {
                "Permission result: $summary"
            }
            refreshStatus()
        }
    }

    @Deprecated("Uses framework startActivityForResult to avoid AndroidX dependency.")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQ_CONFIRM_CREDENTIAL) {
            val verified = resultCode == Activity.RESULT_OK
            val resumed = MikasaRuntimeState.controller.manualResume(authenticatedByOwner = verified)
            feedbackView.text = if (resumed) {
                "Emergency stop cleared after owner verification. Re-checking permissions."
            } else {
                "Owner verification not completed. Emergency stop remains active."
            }
            refreshStatus()
        }
    }

    private fun launchAuthenticatedManualResume() {
        if (!MikasaRuntimeState.controller.currentSnapshot().emergencyStopped) {
            feedbackView.text = "Emergency stop is not active."
            refreshStatus()
            return
        }
        val keyguard = getSystemService(KeyguardManager::class.java)
        // shortcut: uses deprecated framework API to keep zero AndroidX deps; migrate to BiometricPrompt when AndroidX is approved.
        @Suppress("DEPRECATION")
        val confirmIntent = keyguard?.createConfirmDeviceCredentialIntent(
            "MIKASA Resume",
            "Verify owner identity to clear emergency stop"
        )
        if (confirmIntent == null) {
            feedbackView.text = "Set device lock screen credential before resuming"
            refreshStatus()
            return
        }
        try {
            @Suppress("DEPRECATION")
            startActivityForResult(confirmIntent, REQ_CONFIRM_CREDENTIAL)
        } catch (err: RuntimeException) {
            feedbackView.text = "Owner verification unavailable (${err::class.simpleName}). Emergency stop remains active."
            refreshStatus()
        }
    }

    private fun makeButton(label: String, bottomGap: Int, onClick: () -> Unit): Button =
        Button(this).apply {
            text = label
            val lp = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = bottomGap }
            layoutParams = lp
            setOnClickListener { onClick() }
        }

    private fun handleDeviceKeyAction() {
        try {
            val existed = MikasaRuntimeState.keystoreProvider.hasKey()
            val info = MikasaRuntimeState.keystoreProvider.ensureKeyPair(requireUserAuthentication = false)
            val prefix = DeviceKeyFingerprint.formatPrefix(info.sha256Fingerprint)
            val backing = if (info.isStrongBoxBacked) "StrongBox" else "TEE/Keystore"
            feedbackView.text = if (existed) {
                "Device key present ($backing). SHA-256: $prefix"
            } else {
                "Generated EC P-256 key ($backing). SHA-256: $prefix"
            }
        } catch (err: Exception) {
            feedbackView.text = "Device key error: ${err::class.simpleName}: ${err.message ?: "unavailable"}"
        }
        refreshStatus()
    }

    private fun requestMissingRuntimePermissions() {
        val missing = buildList {
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                add(Manifest.permission.RECORD_AUDIO)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            ) {
                add(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
        if (missing.isEmpty()) {
            feedbackView.text = "Microphone and notification permissions already granted."
            refreshStatus()
            return
        }
        requestPermissions(missing.toTypedArray(), REQ_RUNTIME_PERMISSIONS)
    }

    private fun launchClockHandoffTest() {
        val nowMs = System.currentTimeMillis()
        val targetLocal = Instant.ofEpochMilli(nowMs + 120_000L)
            .atZone(ZoneId.systemDefault())
            .toLocalDateTime()
        val spec = ClockHandoffSpec(
            hour = targetLocal.hour,
            minute = targetLocal.minute,
            message = "MIKASA offline test",
            skipUi = false,
            occurrenceId = "clock-handoff:1:$nowMs"
        )
        val launched = AndroidAlarmScheduler(this).presentClockHandoff(spec)
        val hhmm = "%02d:%02d".format(spec.hour, spec.minute)
        feedbackView.text = if (launched) {
            "Clock handoff opened for $hhmm (confirm in Clock; skipUi=false)."
        } else {
            "No Clock handler available for ACTION_SET_ALARM."
        }
    }

    private fun isNotificationsGranted(): Boolean =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        } else {
            true
        }

    private fun isMicrophoneGranted(): Boolean =
        checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    private fun readKeyStatusLine(): String = try {
        val pub = MikasaRuntimeState.keystoreProvider.publicKeyDer()
        if (pub == null) {
            "not generated"
        } else {
            val fp = DeviceKeyFingerprint.fingerprintOfPublicKey(pub)
            "ready (${DeviceKeyFingerprint.formatPrefix(fp)})"
        }
    } catch (err: Exception) {
        "error (${err::class.simpleName})"
    }

    private fun readLocalAlarmCount(): String = try {
        MikasaRuntimeState.alarmStore(this).count().toString()
    } catch (err: Exception) {
        "unavailable (${err::class.simpleName})"
    }

    private fun refreshStatus() {
        val notificationsGranted = isNotificationsGranted()
        val microphoneGranted = isMicrophoneGranted()
        val exactGranted = AndroidAlarmScheduler(this).canScheduleExactAlarms()
        val snap = MikasaRuntimeState.controller.verifyPermissions(
            exactAlarmGranted = exactGranted,
            notificationsGranted = notificationsGranted,
            microphoneGranted = microphoneGranted
        )

        val notificationsLabel = when {
            Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU -> "granted (pre-API 33)"
            notificationsGranted -> "granted"
            else -> "denied"
        }
        val exactLabel = if (exactGranted) "granted" else "denied (Clock handoff)"
        val micLabel = if (microphoneGranted) "granted (foreground only)" else "denied"
        val stopLabel = if (snap.emergencyStopped) {
            "ACTIVE (${snap.lastStopReason ?: "EMERGENCY_STOP"})"
        } else {
            "inactive"
        }
        resumeButton.isEnabled = snap.emergencyStopped

        statusView.text = buildString {
            appendLine("Device: ${Build.MANUFACTURER} ${Build.MODEL}")
            appendLine("Android: ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})")
            appendLine("POST_NOTIFICATIONS: $notificationsLabel")
            appendLine("RECORD_AUDIO: $micLabel")
            appendLine("SCHEDULE_EXACT_ALARM: $exactLabel")
            appendLine("Device key (EC P-256): ${readKeyStatusLine()}")
            appendLine("Local persisted alarms: ${readLocalAlarmCount()}")
            append("Emergency stop: $stopLabel")
        }
    }

    companion object {
        private const val REQ_RUNTIME_PERMISSIONS = 1001
        private const val REQ_CONFIRM_CREDENTIAL = 1002
    }
}
