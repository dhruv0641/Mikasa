package com.mikasa.client

/**
 * Explicit permission and degraded-fallback state machine for the MIKASA Android client.
 *
 * Pure Kotlin (no Android Context dependency) so state transitions stay deterministic and
 * testable on the JVM. Platform adapters must populate verified states from real OS checks
 * (e.g., AlarmManager.canScheduleExactAlarms()) and never assume grants persist across reboot.
 *
 * Canonical requirements: reference/kit/MIKASA.md §§09, 10, 15.
 */
enum class ExactAlarmState {
    /** OS reports canScheduleExactAlarms() == true. */
    GRANTED,

    /**
     * Exact alarm permission absent, revoked, or unverified after reboot.
     * Requested exact alarms must NOT be silently downgraded; offer explicit Clock handoff.
     */
    DENIED_CLOCK_HANDOFF
}

enum class NotificationState {
    GRANTED,
    DENIED_UNAVAILABLE
}

enum class MicrophoneState {
    /** Runtime RECORD_AUDIO granted for visible foreground push-to-talk only. */
    GRANTED_FOREGROUND_ONLY,

    /** Denied or unverified; no background or always-listening audio capture assumed. */
    DENIED_FOREGROUND_DISABLED
}

enum class CaptureStopReason {
    USER_STOP,
    EMERGENCY_STOP,
    SCREEN_LOCKED,
    EXCLUDED_APP_FOREGROUND,
    UNKNOWN_WINDOW_FOREGROUND,
    TARGET_CHANGED,
    PERMISSION_REVOKED,
    REBOOT_UNVERIFIED,
    MEDIA_PROJECTION_CALLBACK
}

/**
 * MediaProjection tokens require fresh user consent per session and must NEVER be saved or reused.
 */
sealed class MediaProjectionState {
    data object Inactive : MediaProjectionState()

    data class ActiveSession(
        val sessionId: String,
        val targetPackage: String,
        val startedAtUtcMs: Long
    ) : MediaProjectionState() {
        init {
            require(sessionId.isNotBlank()) { "sessionId must not be blank" }
            require(targetPackage.isNotBlank()) { "targetPackage must not be blank" }
            require(startedAtUtcMs > 0L) { "startedAtUtcMs must be positive" }
        }
    }
}

sealed class AccessibilityState {
    data object Disabled : AccessibilityState()

    /** Explicit opt-in restricted to non-excluded, user-selected packages only. */
    data class EnabledSelectedPackages(
        val allowedPackages: Set<String>
    ) : AccessibilityState() {
        init {
            require(allowedPackages.isNotEmpty()) { "allowedPackages must not be empty" }
            require(allowedPackages.none { it.isBlank() || it == "*" }) {
                "allowedPackages must contain explicit package names without wildcards"
            }
        }
    }
}

sealed class NotificationListenerState {
    data object Disabled : NotificationListenerState()

    /** Explicit opt-in restricted to non-excluded, user-selected packages only. */
    data class EnabledSelectedPackages(
        val allowedPackages: Set<String>
    ) : NotificationListenerState() {
        init {
            require(allowedPackages.isNotEmpty()) { "allowedPackages must not be empty" }
            require(allowedPackages.none { it.isBlank() || it == "*" }) {
                "allowedPackages must contain explicit package names without wildcards"
            }
        }
    }
}

data class DegradedCapability(
    val capability: String,
    val fallback: String
)

/**
 * Fail-closed policy identifying apps and surfaces where capture, accessibility inspection,
 * and notification reading are strictly prohibited.
 *
 * Unknown/blank package names, work profiles, and secure surfaces (FLAG_SECURE) fail closed.
 * shortcut: keyword matching is a baseline defense; real enrollment must maintain an
 * owner-reviewed package blocklist verified on the OnePlus 12 device.
 */
class ExcludedAppPolicy(
    explicitExcludedPackages: Set<String> = emptySet(),
    excludedKeywords: Set<String> = DEFAULT_EXCLUDED_KEYWORDS
) {
    private val normalizedPackages: Set<String> = explicitExcludedPackages
        .map(::normalizeForMatch)
        .filter { it.isNotEmpty() }
        .toSet()

    private val normalizedKeywords: Set<String> = excludedKeywords
        .map(::normalizeForMatch)
        .filter { it.isNotEmpty() }
        .toSet()

    fun isExcluded(
        packageName: String?,
        isSecureSurface: Boolean = false,
        isWorkProfile: Boolean = false
    ): Boolean {
        if (isSecureSurface || isWorkProfile || packageName.isNullOrBlank()) {
            return true
        }
        val normalized = normalizeForMatch(packageName)
        if (normalized.isEmpty() || normalized in normalizedPackages) {
            return true
        }
        return normalizedKeywords.any { keyword -> normalized.contains(keyword) }
    }

    private fun normalizeForMatch(value: String): String =
        buildString(value.length) {
            for (ch in value) {
                // Strip invisible Unicode Cf format characters while preserving combining marks.
                if (Character.getType(ch) != Character.FORMAT.toInt()) {
                    append(ch)
                }
            }
        }.trim().lowercase()

    fun filterAllowedPackages(packages: Set<String>): Set<String> =
        packages
            .map { it.trim() }
            .filter { it.isNotEmpty() && it != "*" && !isExcluded(it) }
            .toSet()

    companion object {
        val DEFAULT_EXCLUDED_KEYWORDS: Set<String> = setOf(
            "bank",
            "banking",
            "upi",
            "wallet",
            "payment",
            "authenticator",
            "totp",
            "otp",
            "2fa",
            "password",
            "passwd",
            "vault",
            "keepass",
            "bitwarden",
            "onepassword",
            "1password",
            "lastpass",
            "keychain",
            "credentials"
        )
    }
}

/**
 * Immutable snapshot of Android capability grants and active capture lifecycle.
 * Every transition returns a new snapshot; failed checks fail closed.
 */
data class PermissionSnapshot(
    val exactAlarm: ExactAlarmState = ExactAlarmState.DENIED_CLOCK_HANDOFF,
    val notifications: NotificationState = NotificationState.DENIED_UNAVAILABLE,
    val microphone: MicrophoneState = MicrophoneState.DENIED_FOREGROUND_DISABLED,
    val mediaProjection: MediaProjectionState = MediaProjectionState.Inactive,
    val accessibility: AccessibilityState = AccessibilityState.Disabled,
    val notificationListener: NotificationListenerState = NotificationListenerState.Disabled,
    val rebootVerificationPending: Boolean = true,
    val emergencyStopped: Boolean = false,
    val lastStopReason: CaptureStopReason? = null,
    val consumedProjectionSessionIds: Set<String> = emptySet(),
    val observedAtUtcMs: Long = 0L
) {
    /**
     * Attempts to start a MediaProjection capture session.
     * Rejects cached/reused consent tokens, locked screens, emergency-stopped state,
     * unknown windows, secure surfaces, work profiles, and excluded packages.
     */
    fun startMediaProjection(
        freshConsentGranted: Boolean,
        sessionId: String,
        targetPackage: String?,
        isScreenLocked: Boolean,
        isSecureSurface: Boolean,
        isWorkProfile: Boolean,
        nowUtcMs: Long,
        excludedPolicy: ExcludedAppPolicy
    ): PermissionSnapshot {
        if (emergencyStopped) {
            return stopMediaProjection(CaptureStopReason.EMERGENCY_STOP, nowUtcMs)
        }
        if (rebootVerificationPending) {
            return stopMediaProjection(CaptureStopReason.REBOOT_UNVERIFIED, nowUtcMs)
        }
        if (!freshConsentGranted || sessionId.isBlank() || sessionId in consumedProjectionSessionIds) {
            return stopMediaProjection(CaptureStopReason.PERMISSION_REVOKED, nowUtcMs)
        }
        if (isScreenLocked) {
            return stopMediaProjection(CaptureStopReason.SCREEN_LOCKED, nowUtcMs)
        }
        if (targetPackage.isNullOrBlank()) {
            return stopMediaProjection(CaptureStopReason.UNKNOWN_WINDOW_FOREGROUND, nowUtcMs)
        }
        if (excludedPolicy.isExcluded(targetPackage, isSecureSurface, isWorkProfile)) {
            return stopMediaProjection(CaptureStopReason.EXCLUDED_APP_FOREGROUND, nowUtcMs)
        }
        return copy(
            mediaProjection = MediaProjectionState.ActiveSession(
                sessionId = sessionId,
                targetPackage = targetPackage.trim(),
                startedAtUtcMs = nowUtcMs
            ),
            consumedProjectionSessionIds = consumedProjectionSessionIds + sessionId,
            lastStopReason = null,
            observedAtUtcMs = nowUtcMs
        )
    }

    fun stopMediaProjection(
        reason: CaptureStopReason,
        nowUtcMs: Long
    ): PermissionSnapshot = copy(
        mediaProjection = MediaProjectionState.Inactive,
        lastStopReason = reason,
        observedAtUtcMs = nowUtcMs
    )

    fun onScreenLocked(nowUtcMs: Long): PermissionSnapshot =
        if (mediaProjection is MediaProjectionState.ActiveSession) {
            stopMediaProjection(CaptureStopReason.SCREEN_LOCKED, nowUtcMs)
        } else {
            copy(observedAtUtcMs = nowUtcMs)
        }

    fun onForegroundAppChanged(
        packageName: String?,
        isSecureSurface: Boolean,
        isWorkProfile: Boolean,
        nowUtcMs: Long,
        excludedPolicy: ExcludedAppPolicy
    ): PermissionSnapshot {
        val active = mediaProjection as? MediaProjectionState.ActiveSession ?: return copy(
            observedAtUtcMs = nowUtcMs
        )
        return when {
            packageName.isNullOrBlank() ->
                stopMediaProjection(CaptureStopReason.UNKNOWN_WINDOW_FOREGROUND, nowUtcMs)
            excludedPolicy.isExcluded(packageName, isSecureSurface, isWorkProfile) ->
                stopMediaProjection(CaptureStopReason.EXCLUDED_APP_FOREGROUND, nowUtcMs)
            !packageName.trim().equals(active.targetPackage, ignoreCase = true) ->
                stopMediaProjection(CaptureStopReason.TARGET_CHANGED, nowUtcMs)
            else -> copy(observedAtUtcMs = nowUtcMs)
        }
    }

    fun setAccessibilitySelection(
        enabled: Boolean,
        selectedPackages: Set<String>,
        excludedPolicy: ExcludedAppPolicy,
        nowUtcMs: Long
    ): PermissionSnapshot {
        if (!enabled || emergencyStopped) {
            return copy(accessibility = AccessibilityState.Disabled, observedAtUtcMs = nowUtcMs)
        }
        val safePackages = excludedPolicy.filterAllowedPackages(selectedPackages)
        return copy(
            accessibility = if (safePackages.isEmpty()) {
                AccessibilityState.Disabled
            } else {
                AccessibilityState.EnabledSelectedPackages(safePackages)
            },
            observedAtUtcMs = nowUtcMs
        )
    }

    fun setNotificationListenerSelection(
        enabled: Boolean,
        selectedPackages: Set<String>,
        excludedPolicy: ExcludedAppPolicy,
        nowUtcMs: Long
    ): PermissionSnapshot {
        if (!enabled || emergencyStopped) {
            return copy(
                notificationListener = NotificationListenerState.Disabled,
                observedAtUtcMs = nowUtcMs
            )
        }
        val safePackages = excludedPolicy.filterAllowedPackages(selectedPackages)
        return copy(
            notificationListener = if (safePackages.isEmpty()) {
                NotificationListenerState.Disabled
            } else {
                NotificationListenerState.EnabledSelectedPackages(safePackages)
            },
            observedAtUtcMs = nowUtcMs
        )
    }

    fun shouldInspectNotification(
        packageName: String?,
        hasHiddenPreview: Boolean,
        isWorkProfile: Boolean,
        excludedPolicy: ExcludedAppPolicy
    ): Boolean {
        if (emergencyStopped || rebootVerificationPending || hasHiddenPreview) {
            return false
        }
        val listener = notificationListener as? NotificationListenerState.EnabledSelectedPackages
            ?: return false
        if (excludedPolicy.isExcluded(packageName, isSecureSurface = false, isWorkProfile = isWorkProfile)) {
            return false
        }
        val normalized = packageName!!.trim().lowercase()
        return listener.allowedPackages.any { it.lowercase() == normalized }
    }

    /**
     * Marks all dynamic grants degraded after reboot until OS state is explicitly rechecked.
     * Existing offline alarms remain persisted in OfflineAlarmManager's store.
     */
    fun onReboot(nowUtcMs: Long): PermissionSnapshot = copy(
        exactAlarm = ExactAlarmState.DENIED_CLOCK_HANDOFF,
        notifications = NotificationState.DENIED_UNAVAILABLE,
        microphone = MicrophoneState.DENIED_FOREGROUND_DISABLED,
        mediaProjection = MediaProjectionState.Inactive,
        accessibility = AccessibilityState.Disabled,
        notificationListener = NotificationListenerState.Disabled,
        rebootVerificationPending = true,
        lastStopReason = CaptureStopReason.REBOOT_UNVERIFIED,
        observedAtUtcMs = nowUtcMs
    )

    fun onPermissionsVerified(
        exactAlarmGranted: Boolean,
        notificationsGranted: Boolean,
        microphoneGranted: Boolean,
        nowUtcMs: Long
    ): PermissionSnapshot = copy(
        exactAlarm = if (exactAlarmGranted && !emergencyStopped) {
            ExactAlarmState.GRANTED
        } else {
            ExactAlarmState.DENIED_CLOCK_HANDOFF
        },
        notifications = if (notificationsGranted) {
            NotificationState.GRANTED
        } else {
            NotificationState.DENIED_UNAVAILABLE
        },
        microphone = if (microphoneGranted && !emergencyStopped) {
            MicrophoneState.GRANTED_FOREGROUND_ONLY
        } else {
            MicrophoneState.DENIED_FOREGROUND_DISABLED
        },
        rebootVerificationPending = false,
        observedAtUtcMs = nowUtcMs
    )

    /**
     * Local offline emergency stop: immediately halts capture, revokes runtime capabilities,
     * and requires authenticated manual restart. Persisted user alarms are NOT deleted here.
     */
    fun onEmergencyStop(nowUtcMs: Long): PermissionSnapshot = copy(
        microphone = MicrophoneState.DENIED_FOREGROUND_DISABLED,
        mediaProjection = MediaProjectionState.Inactive,
        accessibility = AccessibilityState.Disabled,
        notificationListener = NotificationListenerState.Disabled,
        emergencyStopped = true,
        lastStopReason = CaptureStopReason.EMERGENCY_STOP,
        observedAtUtcMs = nowUtcMs
    )

    /**
     * Clears emergency stop only after owner authentication (biometric/2FA).
     * Voice match alone must never set ownerVerified = true.
     */
    fun onManualRestartAuthenticated(
        ownerVerified: Boolean,
        nowUtcMs: Long
    ): PermissionSnapshot = if (ownerVerified) {
        copy(
            emergencyStopped = false,
            rebootVerificationPending = true,
            exactAlarm = ExactAlarmState.DENIED_CLOCK_HANDOFF,
            notifications = NotificationState.DENIED_UNAVAILABLE,
            microphone = MicrophoneState.DENIED_FOREGROUND_DISABLED,
            mediaProjection = MediaProjectionState.Inactive,
            observedAtUtcMs = nowUtcMs
        )
    } else {
        this
    }

    fun degradedCapabilities(): List<DegradedCapability> = buildList {
        if (emergencyStopped) {
            add(
                DegradedCapability(
                    capability = "emergency_stop",
                    fallback = "Capture and dispatch halted; alarms preserved. Authenticated restart required."
                )
            )
        }
        if (rebootVerificationPending) {
            add(
                DegradedCapability(
                    capability = "post_reboot_verification",
                    fallback = "Permissions shown as degraded until OS grants are rechecked."
                )
            )
        }
        if (exactAlarm == ExactAlarmState.DENIED_CLOCK_HANDOFF) {
            add(
                DegradedCapability(
                    capability = "exact_alarm",
                    fallback = "Explicit Clock app intent handoff required; no silent downgrade."
                )
            )
        }
        if (notifications == NotificationState.DENIED_UNAVAILABLE) {
            add(
                DegradedCapability(
                    capability = "post_notifications",
                    fallback = "In-app status only; reminder banners unavailable."
                )
            )
        }
        if (microphone == MicrophoneState.DENIED_FOREGROUND_DISABLED) {
            add(
                DegradedCapability(
                    capability = "microphone",
                    fallback = "Text input or explicit foreground tap-to-talk after grant."
                )
            )
        }
        if (mediaProjection is MediaProjectionState.Inactive) {
            add(
                DegradedCapability(
                    capability = "media_projection",
                    fallback = "Capture inactive; each new session requires fresh consent."
                )
            )
        }
        if (accessibility is AccessibilityState.Disabled) {
            add(
                DegradedCapability(
                    capability = "accessibility",
                    fallback = "User guidance only; no UI node inspection or action."
                )
            )
        }
        if (notificationListener is NotificationListenerState.Disabled) {
            add(
                DegradedCapability(
                    capability = "notification_listener",
                    fallback = "Notification summaries unavailable."
                )
            )
        }
    }
}
