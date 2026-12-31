# Changes

## 2026-12-31 · Bootstrap

- Preserved the two engineering inputs, extracted the reference kit and initialized local Git.
- Added project instructions, 17 specialist profiles, 26 engineering skills, two pinned instruction skills and coordination records.
- Verified discovery, synthetic kit tests, parallel handoffs and independent configuration review. Fixed timeout, optimized-validation and working-directory issues.
- Kept Headroom disabled after a failed reduction gate. Added a local display fallback. Scheduled no background work. M0 remains next.

## 2026-12-31 · Copilot compatibility and M0-01

- Added the native Copilot project instruction pointer and byte-identical `.github/skills/` mirrors while keeping `.agents/skills/` canonical.
- Made automatic host selection probe `codex --version` with a five-second timeout and fall back to Copilot on launch, timeout or nonzero failure; explicit host selection remains unchanged.
- Completed M0-01 as a read-only Dell/toolchain inventory with independent QA. Recorded resource and toolchain limits; no model or benchmark was run.
- Completed M0-02 public-source research and added the tracked [model manifest](docs/development/M0_MODEL_MANIFEST.md); no artifact was downloaded or selected.
- Verified M1-01 with a separate 50,000-paise cap migration and checksum-tracked transactional runner. Nine synthetic SQLite tests and independent migration review pass; no paid request path exists.
- Verified M1-02 with atomic reservation, release and reconciliation primitives, SQLite state/accounting guards, and concurrency/replay tests. Migration 0003 and an adversarial regression close the independently reported mutable-evidence bypass; all 19 focused tests pass.
- Started M1-03, a deterministic default-deny action-policy boundary with no executor or approval UX.
- Implemented the pure M1-03 policy and six synthetic tests; the 25-test root suite and scoped security review pass. The independent QA agent could not start because its requested model is unsupported, so task sign-off remains pending.
