package com.mikasa.client

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log

data class BootHandlingResult(
    val handled: Boolean,
    val action: String?,
    val snapshot: PermissionSnapshot,
    val rescheduleReport: RebootRescheduleReport? = null,
    val error: String? = null
)

/**
 * Pure-Kotlin boot handler so reboot degradation and safe reschedule-hook behavior
 * remain deterministic and testable on the JVM without Android Context.
 */
object BootCompletedHandler {
    const val ACTION_BOOT_COMPLETED: String = "android.intent.action.BOOT_COMPLETED"
    const val ACTION_LOCKED_BOOT_COMPLETED: String = "android.intent.action.LOCKED_BOOT_COMPLETED"

    private val ALLOWED_ACTIONS: Set<String> = setOf(
        ACTION_BOOT_COMPLETED,
        ACTION_LOCKED_BOOT_COMPLETED
    )

    fun handle(
        action: String?,
        currentSnapshot: PermissionSnapshot,
        nowUtcMs: Long,
        alarmManager: OfflineAlarmManager? = null
    ): BootHandlingResult {
        if (action == null || action !in ALLOWED_ACTIONS) {
            return BootHandlingResult(
                handled = false,
                action = action,
                snapshot = currentSnapshot
            )
        }

        val degraded = currentSnapshot.onReboot(nowUtcMs)
        // Never attempt credential-encrypted store access during Direct Boot locked state.
        if (action == ACTION_LOCKED_BOOT_COMPLETED || alarmManager == null) {
            return BootHandlingResult(
                handled = true,
                action = action,
                snapshot = degraded
            )
        }

        return try {
            val report = alarmManager.rescheduleAfterReboot(nowUtcMs)
            BootHandlingResult(
                handled = true,
                action = action,
                snapshot = degraded,
                rescheduleReport = report
            )
        } catch (err: RuntimeException) {
            BootHandlingResult(
                handled = true,
                action = action,
                snapshot = degraded,
                error = err::class.simpleName ?: "reschedule_failed"
            )
        }
    }
}

/**
 * Marks dynamic permissions degraded on boot/locked-boot and safely invokes the
 * reschedule hook when an encrypted alarm store is wired.
 */
class BootCompletedReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val action = intent?.action
        // Only construct CE SharedPreferences-backed stores after device unlock.
        val alarmManager = if (action == BootCompletedHandler.ACTION_BOOT_COMPLETED) {
            MikasaRuntimeState.ensureInitialized(context)
            MikasaRuntimeState.alarmManager(context)
        } else {
            null
        }
        val result = BootCompletedHandler.handle(
            action = action,
            currentSnapshot = MikasaRuntimeState.controller.currentSnapshot(),
            nowUtcMs = System.currentTimeMillis(),
            alarmManager = alarmManager
        )
        if (!result.handled) return
        MikasaRuntimeState.controller.updateSnapshot(result.snapshot)
        val pendingCount = result.rescheduleReport?.let {
            it.rescheduledExact.size + it.rescheduledReminder.size + it.clockHandoffRequired.size
        } ?: 0
        Log.i(
            TAG,
            "Boot handled action=${result.action} degraded=true pending=$pendingCount error=${result.error ?: "none"}"
        )
    }

    companion object {
        private const val TAG = "MikasaBoot"
    }
}
