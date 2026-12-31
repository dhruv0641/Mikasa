---
name: mikasa-hardware-benchmarking
description: "Inventory MIKASA devices or benchmark CPU, CUDA and ARM"
---

# Inventory MIKASA devices or benchmark CPU, CUDA and ARM

Start with reference/kit/MIKASA.md §03,05,16, kit README and exclusive slot for load.

1. Inspect bench/probe.ps1 before use. Record redacted idle and development-load RAM, VRAM, drivers, power and thermal conditions.
2. Pin build, file hash, template, seed, threads and layers. Test CPU first. Stop standalone bench before loopback server. Separate three launches from warm samples.
3. Check 3 then 30 rounds at 1 and 4 clients. Report completed p50/p95/p99 with n, failures, correctness and 20-minute pressure separately.

Return local raw results and redacted CSV with measured units.

**On failure**

Stop offload below 512 MiB free VRAM or 2 GB available RAM. Mark missing metrics unknown.
