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

## 2026-12-31 · Antigravity recovery, M0-04 initial benchmarks, M1 core, M4/M5/M6/M7 slices

- Established reviewed baseline commits and pushed `mikasa/development` to `https://github.com/dhruv0641/Mikasa.git` (`.local/` excluded, secret/PII scan clean).
- Converted all 17 Codex TOML roles to Antigravity-native `.agents/agents/*.md` (`model: inherit`), preserving `.codex/` and `.github/` untouched; added `docs/agents/ANTIGRAVITY_COMPATIBILITY_REPORT.md` and M8/M9 roadmap milestones.
- Measured initial CPU/GPU benchmarks via Windows-allowed `ollama 0.40.26` (`llamacpp` runner) for SHA-256-verified `Qwen2.5-0.5B-Instruct Q4_K_M` and `qwen3.5:2b-q4_K_M` (`think=false`: 97.0 ms TTFT p50 on RTX 3050 vs 468.0 ms CPU); recorded Windows Application Control block on unsigned `llama.cpp b13852`.
- Completed and independently verified:
  - **M1-03** (`ef1183d`): hardened deterministic policy (`Enum`, `slots=True`, expiry, destination, emergency stop, device revocation, `BLOCK`-first precedence, `classify_prohibited_alias`, `evaluate_plan`).
  - **M1-04** (`f1b9c58`): typed tool/agent registries, strict frozen Pydantic v2 schemas for all 12 `openapi.yaml` operations, DAG cycle validator, `contact_id`/target-arg alias scanning, `DuplicateEffectError`, and `approved=True`-gated `SyntheticExecutor`.
  - **M1-05** (`56a3ef3`): migrations `0004`–`0005` and durable `brain/scheduler.py` (atomic admission, idempotency conflict, leases/fencing, single-use approvals, revocation/policy enforcement, crash recovery `dispatched -> unknown`, audited emergency stop).
  - **M1-06a** (`4a22c8c`): `brain/auth.py` (disabled-by-default timing-safe synthetic auth), `brain/router.py` (**12/12** EN/HI/GU/mixed/romanized cases in 0.644 ms, quote-stripped injection defense, `_BLOCK_RE` before `_SUMMARIZE_RE`), `brain/inference.py` (strict `127.0.0.1` loopback adapter).
  - **M1-06b** (`6011367`): loopback FastAPI control plane `brain/api.py` (7 endpoints, auth-before-parse on all 5 protected routes, strict body/CL/ASCII checks, zero docs/CORS/paid routes) and offline `brain/cli.py`.
  - **M6** (`cf16d19`): migration `0006` + `brain/memory.py` (`SEC-02` DB/app enforcement, Gujarati-safe FTS5 `categories 'L* N* M*'`, rollback journal `DELETE`, revocation + derivative purge, fail-closed post-restore tombstone replay).
  - **M6b** (`3c4b547`): isolated `brain/learning.py` (zero executor/API/OS/network imports, overnight/interactive/stop pauses, `MAX_ATTEMPTS=3`, NFKC/`Cf` injection quarantine, eval regression/denominator checks, 10-field feedback ledger).
  - **M4-Windows** (`72ba36f`): read-only `apps/windows/monitor.py` live telemetry probe and pure NFKC allowlisted app resolver.
  - **M4-Dashboard** (`57b4bb2`): zero-dep, strict-CSP (`object-src 'none'`, `redirect: "error"`), WCAG-AA local dashboard under `apps/dashboard/`.
- Implemented and locally tested (awaiting independent QA/security review after subagent 429 quota reset):
  - **M5-Integrations** (`44f0f68`): `brain/integrations.py` (28/28 tests OK).
  - **M2/M3-Perception** (`abaadda`): `brain/perception.py` + `tests/test_perception.py` (8/8 tests OK).
  - **M7-DevOps** (`c237cb1`): `ops/backup_restore.py` (5/5 tests OK) + `.github/workflows/ci.yml`.
- Added **M2-Android** (`a89975d`): least-privilege Kotlin MVP scaffold under `apps/android/` (NOT compiled, UNVERIFIED on OnePlus 12).
- Total passing automated checks: **178** (`166` root + `5` kit + `7` bootstrap).

## 2026-12-31 · M5 extension, dashboard hardening, local P1/P2 tools, and vertical slice

- **M5-Extension** (`1f3691b`): gesture-only MV3 active-tab reader under `apps/extension/` with sensitive-host exclusion, strict CSP, and `10/10` Node helper checks.
- **M4-Dashboard hardening** (`99f29d0`): 256 KiB SSE buffer cap, `clearSession()` stops polling and clears form inputs, and inline stop dialog shows offline CLI fallback command.
- **M6-LocalTools & Vertical Slice** (`c73ea5b`): added `brain/tools_local.py` (F24, F28, F31–F34) and `tests/test_vertical_slice.py` verifying EN/HI/GU/mixed/romanized routing through loopback FastAPI, scheduler, `SyntheticExecutor`, SSE, Gujarati FTS5 memory, backup/restore tombstone replay, and emergency stop.
- Total passing automated checks: **185 Python checks** (`173` root + `5` kit + `7` bootstrap) + **46 JS checks** (`36` dashboard + `10` extension).

## 2026-12-31 · Pairing/2FA, hardened dashboard server, docs, P2 tools, and live Chromium/uvicorn smoke

- **M4/SEC-03 & M4-Dashboard server** (`39d0494`): added `brain/pairing.py` (single-use HMAC challenge, mandatory 2FA, short revocable sessions, voice rejected for 2FA), `apps/dashboard/serve.py` (`127.0.0.1`-only, HTTP CSP `frame-ancestors 'none'`, `X-Frame-Options: DENY`), `docs/adr/0001-control-plane-and-storage.md`, `docs/threats/THREAT_MODEL.md`, `docs/runbooks/INCIDENT_AND_RECOVERY.md`, and updated `REQUIREMENTS_MATRIX.md`.
- **M8 P2 read-only/preview tools** (`6e53353`, `bde21ba`): added `brain/assistant_tools.py` (F08, F09, F11, F12, F19, F30) + cross-platform path separator fix caught by Linux CI.
- **Live smoke checks:** Real loopback `uvicorn` + `apps/dashboard/serve.py` verified (`health` unauth/auth + `POST /v1/stop` `202`). Headless Chromium verified `390x844` and `1280x800` (0 overflow, 0 CSP/console errors, Escape dismiss, unauthenticated stop reports `NOT SENT (AUTH OR URL MISSING)`).
- Total passing automated checks: **196 Python checks** (`184` root + `5` kit + `7` bootstrap) + **46 JS checks** — green on GitHub Actions CI (`52950893944`).
