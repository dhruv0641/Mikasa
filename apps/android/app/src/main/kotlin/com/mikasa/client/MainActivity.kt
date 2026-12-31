package com.mikasa.client

import android.app.Activity
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/**
 * Minimal in-process state controller bridging Activity and Receivers without AndroidX bloat.
 * shortcut: in-memory only; wire encrypted SQLCipher + Keystore persistence in a later slice.
 */
class MikasaRuntimeController(
    initialSnapshot: PermissionSnapshot = PermissionSnapshot(),
    val triggerHandler: AlarmTriggerHandler = AlarmTriggerHandler(),
    private val alarmManagerProvider: () -> OfflineAlarmManager? = { null },
    private val nowProvider: () -> Long = System::currentTimeMillis
) {
    @Volatile
    private var snapshot: PermissionSnapshot = initialSnapshot

    @Synchronized
    fun currentSnapshot(): PermissionSnapshot = snapshot

    @Synchronized
    fun emergencyStop(): PermissionSnapshot {
        snapshot = snapshot.onEmergencyStop(nowProvider())
        return snapshot
    }

    @Synchronized
    fun handleBoot(action: String?): BootHandlingResult {
        val result = BootCompletedHandler.handle(
            action = action,
            currentSnapshot = snapshot,
            nowUtcMs = nowProvider(),
            alarmManager = alarmManagerProvider()
        )
        snapshot = result.snapshot
        return result
    }
}

internal object MikasaRuntimeState {
    val controller: MikasaRuntimeController = MikasaRuntimeController()
}

/**
 * Minimal launcher Activity using framework views only (no Compose/AndroidX).
 * Displays honest scaffold status and provides an offline local emergency-stop button
 * that halts capture/dispatch while preserving persisted local alarms.
 */
class MainActivity : Activity() {
    private lateinit var statusView: TextView
    private lateinit var feedbackView: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val padding = (24 * resources.displayMetrics.density).toInt()
        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(padding, padding, padding, padding)
        }

        val titleView = TextView(this).apply {
            text = "MIKASA"
            textSize = 24f
        }
        val scaffoldView = TextView(this).apply {
            text = "Scaffold — device pairing & encrypted store pending"
            textSize = 16f
            setPadding(0, padding / 2, 0, padding / 2)
        }
        statusView = TextView(this).apply {
            textSize = 14f
            setPadding(0, 0, 0, padding / 2)
        }
        val stopButton = Button(this).apply {
            text = "Emergency Stop (Offline)"
            setOnClickListener {
                MikasaRuntimeState.controller.emergencyStop()
                feedbackView.text = "Emergency stop active locally. Existing alarms preserved."
                refreshStatus()
            }
        }
        feedbackView = TextView(this).apply {
            text = "Local alarms are preserved on emergency stop."
            textSize = 13f
            setPadding(0, padding / 2, 0, 0)
        }

        layout.addView(titleView)
        layout.addView(scaffoldView)
        layout.addView(statusView)
        layout.addView(stopButton)
        layout.addView(feedbackView)
        setContentView(layout)
        refreshStatus()
    }

    override fun onResume() {
        super.onResume()
        refreshStatus()
    }

    private fun refreshStatus() {
        val snap = MikasaRuntimeState.controller.currentSnapshot()
        statusView.text = buildString {
            appendLine("Emergency stopped: ${snap.emergencyStopped}")
            appendLine("Reboot verification pending: ${snap.rebootVerificationPending}")
            appendLine("Exact alarm: ${snap.exactAlarm}")
            appendLine("Media projection: ${if (snap.mediaProjection is MediaProjectionState.Inactive) "inactive" else "active"}")
            append("Degraded capabilities: ${snap.degradedCapabilities().size}")
        }
    }
}
