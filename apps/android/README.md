# MIKASA Android Client (MVP Scaffold)

**Build status:** `COMPILED (debug APK) & JVM UNIT-TESTED (12/12 passed, --offline)`
**Device status:** `UNVERIFIED ON ONEPLUS 12`

Built and unit-tested locally on the Dell using JDK 17 (`jbr-17.0.14`), Gradle `8.13`, AGP `8.2.2`, Kotlin `1.9.22`, Android SDK `compileSdk = 34` / `targetSdk = 34` / `buildToolsVersion = "34.0.0"`, and `junit:junit:4.13.2`. Initial `--offline` run fetched missing `com.android.tools.build:aapt2:8.2.2-10154469-windows.jar` once online; subsequent full `--offline` run succeeded (`BUILD SUCCESSFUL in 44s`, 39 actionable tasks: 13 executed, 26 up-to-date).

- Debug APK: `app/build/outputs/apk/debug/app-debug.apk` (`2,575,190` bytes, gitignored).
- Unit test report: `app/build/test-results/testDebugUnitTest/TEST-com.mikasa.client.MikasaCoreTest.xml` (`tests="12" skipped="0" failures="0" errors="0"`, `0.181s`).
- Build command (no `local.properties` committed; pass `ANDROID_HOME` and `JAVA_HOME` in environment):
  ```powershell
  $env:JAVA_HOME = "<jdk-17-home>"
  $env:ANDROID_HOME = "<android-sdk-home>"
  <gradle-8.13.bat> assembleDebug testDebugUnitTest --offline --no-daemon
  ```

No physical OnePlus 12 device verification or instrumented Android test has been performed.

## Contents

| File | Purpose |
|---|---|
| `.gitignore` | Ignores `local.properties`, `.gradle/`, `build/`, `app/build/`, `*.apk`, `*.aab`, `*.jks`, `*.keystore`. |
| `settings.gradle.kts`, `build.gradle.kts`, `app/build.gradle.kts` | Gradle configuration pinned to AGP `8.2.2`, Kotlin `1.9.22`, SDK `34`, JDK `17`, and `testImplementation("junit:junit:4.13.2")` only. |
| `app/src/main/AndroidManifest.xml` | Least-privilege manifest (`SCHEDULE_EXACT_ALARM`, `POST_NOTIFICATIONS`, `RECEIVE_BOOT_COMPLETED`, `RECORD_AUDIO` only; `allowBackup="false"`, `usesCleartextTraffic="false"`, `<queries>` for Clock `SET_ALARM`/`SET_TIMER`). |
| `app/src/main/kotlin/com/mikasa/client/PermissionState.kt` | Pure-Kotlin permission & capture degradation state machine (per-session MediaProjection consent, excluded banking/OTP/authenticator/password-manager apps, reboot degradation, offline emergency stop). |
| `app/src/main/kotlin/com/mikasa/client/OfflineAlarmManager.kt` | Deterministic alarm vs reminder routing, `Asia/Kolkata` timezone resolution, `scheduleId:revision:utcMs` occurrence deduplication, explicit Clock handoff fallback (`skipUi = false`), reboot rescheduling contract, offline note draft store interface. |
| `app/src/main/kotlin/com/mikasa/client/MikasaApiClient.kt` | Strict OpenAPI 3.1 (`openapi.yaml`) and JSON Schema (`event.schema.json`) models, mTLS/session interfaces, HTTPS + approved-host guard, fail-closed `UnconfiguredMikasaApiClient`. |
| `app/src/main/kotlin/com/mikasa/client/MainActivity.kt` | Minimal framework `Activity` (no Compose/AndroidX), `MikasaRuntimeController`, honest scaffold status, offline emergency-stop button (preserves local alarms). |
| `app/src/main/kotlin/com/mikasa/client/BootCompletedReceiver.kt` | Handles `BOOT_COMPLETED` / `LOCKED_BOOT_COMPLETED` (degrades permissions via `onReboot`, skips CE store on locked boot, never crashes if store unconfigured/throws). |
| `app/src/main/kotlin/com/mikasa/client/AlarmTriggerReceiver.kt` | Internal-only (`exported="false"`) local occurrence receiver with `scheduleId:revision:utcMs` validation, in-memory dedup registry, and permission-checked local notification placeholder. |
| `app/src/test/kotlin/com/mikasa/client/MikasaCoreTest.kt` | JVM JUnit 4 suite (12 tests) covering MediaProjection non-reuse & stop triggers, excluded apps/work profiles, accessibility/notification listener filtering & hidden previews, offline emergency stop preserving alarms, exact alarm Clock handoff, `scheduleId:revision:utcMs` dedup & reboot rescheduling, API client HTTPS/host/UUID/SHA-256/fail-closed checks, and `BootCompletedHandler`/`AlarmTriggerHandler`/`MikasaRuntimeController`. |

## Permission & Fallback Table

Aligned with `reference/kit/MIKASA.md` §§09, 10, 15.

| Capability | Permission / Mechanism | Fallback When Denied or Unavailable |
|---|---|---|
| Exact alarms | `SCHEDULE_EXACT_ALARM` (`canScheduleExactAlarms()`) | Explicit `Clock` app handoff (`ACTION_SET_ALARM`, `skipUi = false`). Never silently downgrade a requested exact alarm. |
| Local reminders | Inexact local scheduling when exact delivery is not requested | Explicit Clock handoff if user requests exact delivery without grant. |
| Post-reboot state | `RECEIVE_BOOT_COMPLETED` | Mark permissions degraded until OS recheck; re-evaluate persisted occurrences and report missing exact grants for Clock handoff. |
| Notifications | `POST_NOTIFICATIONS` | In-app status only; reminder banners unavailable. |
| Microphone | `RECORD_AUDIO` (runtime, foreground push-to-talk only) | Text input or explicit foreground tap-to-talk after grant. No background always-listening assumption. |
| Live screen capture | `MediaProjection` per-session fresh consent | Stop immediately on lock, revocation, emergency stop, target change, or excluded/unknown window. Never save or reuse consent token. |
| UI navigation | Opt-in `AccessibilityService` (selected non-excluded packages only) | User guidance only; never bypass secure surfaces (`FLAG_SECURE`). |
| Notification access | Opt-in `NotificationListenerService` (selected non-excluded packages only) | Report unavailable for excluded apps, work profiles, or hidden previews. |
| Emergency stop | Local offline stop + optional paired `POST /v1/stop` | Halt capture/dispatch and revoke active grants locally even offline. Preserve persisted alarms unless explicitly canceled. Authenticated manual restart required. |

## Intentionally Excluded Permissions

Not declared in `AndroidManifest.xml`: `USE_EXACT_ALARM`, `MANAGE_EXTERNAL_STORAGE`, `READ_EXTERNAL_STORAGE`, `WRITE_EXTERNAL_STORAGE`, `ACCESS_BACKGROUND_LOCATION`, `SYSTEM_ALERT_WINDOW`, `QUERY_ALL_PACKAGES`, `REQUEST_INSTALL_PACKAGES`, `BIND_DEVICE_ADMIN`. `INTERNET` and `FOREGROUND_SERVICE*` are deferred until the paired mTLS transport and foreground capture UI are wired and security-reviewed.

## Required Owner Manual Steps (OnePlus 12 / OxygenOS / Android 17)

1. Confirm Gradle wrapper pinning (`gradlew`) and verify checksums if reproducing outside the local Dell cache (JDK 17, SDK 34, Gradle 8.13, AGP 8.2.2, Kotlin 1.9.22 are already installed locally).
2. Confirm exact `minSdk`/`targetSdk` behavior on the OnePlus 12 OxygenOS / Android 17 build (especially background audio and audio focus restrictions).
3. Wire concrete Android components (`MainActivity`, `BootCompletedReceiver`, `AlarmTriggerReceiver`, Keystore mTLS `DeviceCertificateProvider`, encrypted SQLCipher `AlarmOccurrenceStore` and `OfflineNoteDraftStore`, consent UI for `MediaProjection`, `AccessibilityService`, and `NotificationListenerService`) and review package blocklist against installed banking/OTP/authenticator/password-manager apps.
4. Run real-device verification (authorized OnePlus 12 only):
   - Grant and revoke `SCHEDULE_EXACT_ALARM`; verify explicit Clock handoff fallback (`skipUi = false`).
   - Schedule an alarm offline (airplane mode) and verify exact occurrence deduplication and readback.
   - Reboot phone; confirm degraded-permission banner and reschedule report.
   - Test screen lock, rotation, split-screen, Doze, battery saver, OxygenOS background restrictions, and force-stop.
   - Verify `MediaProjection` stops immediately on lock, revocation, emergency stop, target change, and excluded/secure window; verify fresh consent is required to restart.
   - Verify hidden notification previews and excluded apps fail closed.
   - Trigger offline emergency stop; confirm capture/dispatch stop while existing user alarms remain preserved.
   - Verify mTLS pairing, short-lived bearer token rotation, and `POST /v1/stop` propagation over private overlay only (no cleartext, no public endpoints).

## Not Implemented Yet

- Android `Activity`, `BroadcastReceiver`, `Service`, and Compose UI.
- Real HTTP/mTLS transport implementation and JSON codec (add only after dependency pinning).
- Encrypted SQLite/SQLCipher persistence for alarms, drafts, and tombstones.
- Voice/VAD/wake/OCR pipeline.
- Instrumented Android tests (`androidTest`) and physical OnePlus 12 verification.
- Gradle wrapper (`gradlew`, `gradle/wrapper/`) in VCS (builds currently invoke locally installed Gradle `8.13`).
