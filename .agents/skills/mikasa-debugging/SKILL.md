---
name: mikasa-debugging
description: "Reproduce a MIKASA failure and verify a minimal fix"
---

# Reproduce a MIKASA failure and verify a minimal fix

Start with reference/kit/MIKASA.md §07,17, failing evidence and revision.

1. Save the original error and reduce to a synthetic fixture. Trace request ID, lease, policy and clock without payloads.
2. Compare against a working control, vary one factor and locate the first invalid transition. Inspect all callers before editing.
3. Run the reproducer before and after, adjacent negative paths and restart recovery.

Return root cause, focused diff and regression evidence.

**On failure**

Freeze uncertain writes and report missing evidence instead of guessing.
