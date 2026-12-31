---
name: mikasa-code-review
description: "Independently review MIKASA changes for correctness and simplicity"
---

# Independently review MIKASA changes for correctness and simplicity

Start with reference/kit/MIKASA.md §15,18, baseline and assigned diff.

1. Read requirements and changed callers including new untracked files. Trace one happy path and a denied, stale or interrupted path.
2. Inspect test oracles, ownership, duplication, resource cost, privacy and rollback. Do not edit the reviewed work.
3. Reproduce suspected failures with disposable inputs or identify the exact unsupported assumption. Rank by impact.

Return severity, path and line, reproduction, correction and coverage gaps.

**On failure**

Disclose conflicts or missing evidence. Return critical findings before integration.
