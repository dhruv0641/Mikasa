---
name: mikasa-orchestration
description: "Plan or resume a MIKASA milestone and delegate disjoint tasks"
---

# Plan or resume a MIKASA milestone and delegate disjoint tasks

Start with reference/kit/MIKASA.md §18, current status and requirement IDs.

1. Draw dependency edges and assign one writer per path plus an independent oracle. Reserve the GPU separately.
2. Release only ready nodes, at most three children. Send exact scopes, chapters, checks and stop conditions. Collect twelve fields.
3. Compare handoffs against diffs, rerun affected and cross-module tests, then record decisions and evidence.

Return task graph and integrated status.

**On failure**

Freeze conflicting writes, return concrete findings to owners and re-test.
