---
name: mikasa-api-contracts
description: "Design or test MIKASA FastAPI, event or streaming contracts"
---

# Design or test MIKASA FastAPI, event or streaming contracts

Start with reference/kit/MIKASA.md §07–08, kit contracts and approved version.

1. Compare paths and models against OpenAPI 3.1. Require device and session, reject coercion, extras and invalid UUIDs.
2. Bind idempotency to device, key and digest. Persist before 202, return 409 for changed replay and version structured errors.
3. Test duplicate admission, partial streams, missing terminator, cursor gaps, approval expiry and cancellation after dispatch.

Return contract proposal, compatibility diff and fixtures.

**On failure**

Block incompatible changes and reconcile unknown effects without retransmission.
