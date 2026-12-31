---
name: mikasa-cloud-deployment
description: "Plan or verify a MIKASA private deployment, OCI node or restore"
---

# Plan or verify a MIKASA private deployment, OCI node or restore

Start with reference/kit/MIKASA.md §03,17, authorized deployment scope and recovery point.

1. Verify one Mumbai account, current free labels, existing allocations and replacement overlap. Budget 1488 OCPU-hours and 8928 GB-hours for the proposed 31 days.
2. Plan a non-root restricted public-job worker on private networking. Keep dashboard, inference, private data and keys off public interfaces.
3. Test denied ingress, local continuity on loss and isolated restore with tombstones and no effect replay.

Return deployment plan, observed health and rollback steps.

**On failure**

Skip OCI when capacity or cost is uncertain. Never enable automatic upgrades.
