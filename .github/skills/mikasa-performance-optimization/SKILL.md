---
name: mikasa-performance-optimization
description: "Diagnose MIKASA latency, KV cache pressure or scheduling regressions"
---

# Diagnose MIKASA latency, KV cache pressure or scheduling regressions

Start with reference/kit/MIKASA.md §07 and 16, paired control traces.

1. Separate endpointing, queue, prefill, first visible content and verified finish. Find the slowest measured stage.
2. Change one factor such as prompt length, threads or cache key. Isolate session, user and policy. Keep one GPU generation and prioritize stop.
3. Repeat identical workloads, compare tail latency, memory, correctness and failures with clients contending.

Return paired profile and decision with rollback point.

**On failure**

Revert regressions or collect more pairs when differences are inconclusive.
