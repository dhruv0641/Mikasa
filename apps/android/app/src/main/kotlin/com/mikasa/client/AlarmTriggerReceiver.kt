package com.mikasa.client

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log

/**
 * In-memory occurrence deduplication registry keyed by `scheduleId:revision:utcMs`.
 * shortcut: in-memory only; replace with encrypted SQLCipher persistence before release.
 */
class OccurrenceDedupRegistry(
    private val maxEntries: Int = 512
) {
    init {
        require(maxEntries >= 1) { "maxEntries must be >= 1" }
    }

    private val seen = LinkedHashSet<String>()

    @Synchronized
    fun markFiredIfNew(occurrenceId: String): Boolean {
        if (!isValidOccurrenceId(occurrenceId)) return false
        if (occurrenceId in seen) return false
        if (seen.size >= maxEntries) {
            val iterator = seen.iterator()
            if (iterator.hasNext()) {
                iterator.next()
                iterator.remove()
            }
        }
        seen.add(occurrenceId)
        return true
    }

    @Synchronized
    fun hasFired(occurrenceId: String): Boolean = occurrenceId in seen

    companion object {
        fun isValidOccurrenceId(occurrenceId: String?): Boolean {
            if (occurrenceId.isNullOrBlank()) return false
            val parts = occurrenceId.split(':')
            if (parts.size != 3) return false
            val scheduleId = parts[0]
            val revision = parts[1].toIntOrNull() ?: return false
            val utcMs = parts[2].toLongOrNull() ?: return false
            return scheduleId.isNotBlank() && revision >= 1 && utcMs > 0L
        }
    }
}

sealed class AlarmTriggerResult {
    data class Fired(val occurrenceId: String, val notificationAttempted: Boolean) : AlarmTriggerResult()
    data class DuplicateIgnored(val occurrenceId: String) : AlarmTriggerResult()
    data class Rejected(val reason: String) : AlarmTriggerResult()
}

/**
 * Pure-Kotlin trigger handler enforcing action check, `scheduleId:revision:utcMs` validation,
 * and deduplication without performing any privileged external action.
 */
class AlarmTriggerHandler(
    private val dedup: OccurrenceDedupRegistry = OccurrenceDedupRegistry()
) {
    fun handle(
        action: String?,
        occurrenceId: String?,
        notifier: (occurrenceId: String) -> Boolean
    ): AlarmTriggerResult {
        if (action != AlarmTriggerReceiver.ACTION_ALARM_TRIGGERED) {
            return AlarmTriggerResult.Rejected("unexpected_action")
        }
        if (occurrenceId == null || !OccurrenceDedupRegistry.isValidOccurrenceId(occurrenceId)) {
            return AlarmTriggerResult.Rejected("invalid_occurrence_id")
        }
        if (!dedup.markFiredIfNew(occurrenceId)) {
            return AlarmTriggerResult.DuplicateIgnored(occurrenceId)
        }
        val notified = notifier(occurrenceId)
        return AlarmTriggerResult.Fired(occurrenceId, notified)
    }
}

/**
 * Internal-only (`android:exported="false"`) receiver for local alarm occurrences.
 * Never requests USE_EXACT_ALARM and never executes privileged actions on trigger.
 */
class AlarmTriggerReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val result = MikasaRuntimeState.controller.triggerHandler.handle(
            action = intent?.action,
            occurrenceId = intent?.getStringExtra(EXTRA_OCCURRENCE_ID)
        ) { occurrenceId ->
            postLocalNotificationIfAllowed(context, occurrenceId)
        }
        when (result) {
            is AlarmTriggerResult.Fired ->
                Log.i(TAG, "Alarm occurrence fired id=${result.occurrenceId} notified=${result.notificationAttempted}")
            is AlarmTriggerResult.DuplicateIgnored ->
                Log.i(TAG, "Duplicate alarm occurrence ignored id=${result.occurrenceId}")
            is AlarmTriggerResult.Rejected ->
                Log.w(TAG, "Alarm trigger rejected reason=${result.reason}")
        }
    }

    private fun postLocalNotificationIfAllowed(context: Context, occurrenceId: String): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            return false
        }
        val manager = context.getSystemService(NotificationManager::class.java) ?: return false
        val channel = NotificationChannel(
            CHANNEL_ID,
            "MIKASA Local Alarms",
            NotificationManager.IMPORTANCE_HIGH
        )
        manager.createNotificationChannel(channel)
        val notification = Notification.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
            .setContentTitle("MIKASA alarm")
            .setContentText("Local occurrence ready (scaffold placeholder)")
            .setAutoCancel(true)
            .build()
        manager.notify(occurrenceId.hashCode(), notification)
        return true
    }

    companion object {
        const val ACTION_ALARM_TRIGGERED: String = "com.mikasa.client.ACTION_ALARM_TRIGGERED"
        const val EXTRA_OCCURRENCE_ID: String = "com.mikasa.client.EXTRA_OCCURRENCE_ID"
        private const val CHANNEL_ID = "mikasa_alarms_local"
        private const val TAG = "MikasaAlarm"
    }
}
