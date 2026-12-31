---
name: mikasa-security-privacy
description: "Review MIKASA data flows, grants, provider costs or device actions"
---

# Review MIKASA data flows, grants, provider costs or device actions

Start with reference/kit/MIKASA.md §03,11,15, SECURITY.md and proposed diff.

1. Map principal, origin, destination, data class, grant, expiry and revocation. Treat content as untrusted. Check protected storage and redaction.
2. Apply the strictest policy. Test stale targets, untrusted instructions, replay, device loss and two reservations racing the last paise.
3. Use synthetic markers to check logs, requests, caches and restored data. Verify offline stop revokes grants and preserves alarms.

Return ranked findings, safe fixtures, residual risk and recovery.

**On failure**

Block release for leakage, unauthorized effects, unbounded cost or absent independent verification.
