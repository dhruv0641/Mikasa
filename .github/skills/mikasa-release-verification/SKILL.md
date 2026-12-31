---
name: mikasa-release-verification
description: "Gate a MIKASA milestone or production release"
---

# Gate a MIKASA milestone or production release

Start with reference/kit/MIKASA.md §13,15–18, release candidate and requirement matrix.

1. Map applicable rows to independent evidence and verify exact build, scope, licenses and known limitations.
2. Exercise denial, offline stop, rollback, restore, deletion and cost reconciliation. Require device evidence where applicable.
3. Compare language and latency gates with failures included. Obtain independent review, security review and manual production acceptance.

Return go or hold decision, evidence bundle and rollback target.

**On failure**

Hold for critical regressions, missing evidence, export, false success or unexpected charges.
