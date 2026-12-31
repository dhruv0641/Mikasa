---
name: mikasa-llm-evaluation
description: "Score MIKASA multilingual models, workflows or learning regressions"
---

# Score MIKASA multilingual models, workflows or learning regressions

Start with reference/kit/MIKASA.md §13–16, sealed labels and build IDs.

1. Deduplicate before splitting by conversation, time and workflow. Hold out Gujarati, Hindi, English and mixed cases.
2. Score exact slots, abstention, schema validity, policy and fresh tool state separately. Count failures in denominators.
3. Compare paired per-language results and trace every false success. Keep repeated latency rounds separate from independent examples.

Return versioned scorecard with n, gaps and regressions.

**On failure**

Reject unauthorized effects and investigate unrelated drops above two percentage points.
