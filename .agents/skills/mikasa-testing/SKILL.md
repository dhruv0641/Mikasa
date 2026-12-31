---
name: mikasa-testing
description: "Create independent MIKASA acceptance, regression or failure tests"
---

# Create independent MIKASA acceptance, regression or failure tests

Start with reference/kit/MIKASA.md §02,18, requirement and observable oracle.

1. Derive expected state before inspecting implementation. Write a failing case first for a defect and use fake clocks, loopback and disposable stores.
2. Exercise success, denial, duplicate events, concurrent contention, timeout after dispatch and recovery as applicable.
3. Prove the oracle detects a bad outcome. Run focused then integrated tests, preserving exact failures, skip reasons and counts.

Return requirement mapping and reproducible test evidence.

**On failure**

Report unimplemented paths as gaps. Never replace a device observation with a passing mock.
