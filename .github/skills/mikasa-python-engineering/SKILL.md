---
name: mikasa-python-engineering
description: "Implement or fix typed Python in the MIKASA brain and workers"
---

# Implement or fix typed Python in the MIKASA brain and workers

Start with reference/kit/MIKASA.md §07–08, assigned port and interpreter.

1. Inspect import direction and existing lock. Use an isolated environment, standard library and typed boundaries.
2. Bound queue sizes, deadlines and cancellation. Keep blocking model and SQLite work off the event loop. Redact exceptions.
3. Run focused unit tests for invalid types, cancellation and cleanup, then the caller suite with the locked interpreter.

Return scoped patch and exact test results.

**On failure**

Propagate a typed failure and release leases on interruption.
