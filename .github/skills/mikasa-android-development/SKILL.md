---
name: mikasa-android-development
description: "Build OnePlus Kotlin services, capture, alarms or offline behavior"
---

# Build OnePlus Kotlin services, capture, alarms or offline behavior

Start with reference/kit/MIKASA.md §09,15, target SDK and OEM build.

1. Map foreground lifecycle and each opt-in. Use one fresh MediaProjection consent, selected accessibility packages and visible capture stop.
2. Persist alarm occurrence locally. Check exact permission and offer explicit Clock handoff when denied. Recheck grants after reboot.
3. Test lock, rotation, Doze, offline alarm readback, hidden notifications, process death and revocation.

Return Kotlin change, device matrix and fallback evidence.

**On failure**

Release resources on lock or change. Never bypass secure screens.
