# Next task · Independent review & live integration

Current branch: `mikasa/development` (synced with `origin/mikasa/development`).

**Verified baseline:** 178 automated checks pass (`166` root + `5` kit + `7` bootstrap). M0-01/M0-02, M1-01..M1-06b (synthetic core brain + loopback FastAPI + CLI), M6/M6b (memory/FTS5/tombstones + isolated learning/eval/feedback), M4-Windows monitor/resolver, and M4-Dashboard (static/security) are verified.

## Immediate next actions (when subagent quota resets ~15:14Z / 20:44 IST)

1. **Independent QA & security review of the 3 newly committed modules:**
   - `M5-Integrations`: `brain/integrations.py` + `tests/test_integrations.py` (28/28 local pass).
   - `M2/M3-Perception`: `brain/perception.py` + `tests/test_perception.py` (8/8 local pass).
   - `M7-DevOps`: `ops/backup_restore.py` + `tests/test_backup_restore.py` (5/5 local pass) + `.github/workflows/ci.yml`.
2. **Wire dashboard + local FastAPI live smoke test:**
   - Serve `apps/dashboard/` with HTTP security headers (`frame-ancestors 'none'`, `X-Frame-Options: DENY`), fix remaining LOW dashboard items (`clearSession()` stopping polling + clearing form inputs, SSE buffer cap), and verify against loopback `brain/api.py`.
3. **Production-hardening prerequisites:**
   - Evaluate and pin SQLCipher (with FTS5 + WAL-reset fix check) to close the encryption-at-rest gap in `SEC-02`.
   - Implement mTLS + OS-protected device key auth adapter (`AuthPort`) and 2FA owner proof for `resume_after_stop`.
   - Implement owner-approved spending workflow + provider-side cap verification before enabling any paid route.
4. **Hardware / owner-dependent gates:**
   - `M0-03`: Connect authorized OnePlus 12 (Android 17 / OxygenOS) and provision pinned Kotlin/Gradle/Android SDK to compile and test `apps/android/`.
   - `M0-04`/`M0-05`: Benchmark remaining candidates (`Qwen3-0.6B`, `Qwen3.5-0.8B`, `Gemma 3 1B`, `Qwen2.5-1.5B`, `Qwen3-1.7B`, `Qwen3-4B`, `Qwen3.5-4B`) and vision projectors via Windows-allowed `ollama` runner with per-candidate memory gating, 4-client concurrency, and 20-minute thermal stability.
   - Verify Oracle Always Free Mumbai A1 eligibility before any OCI provisioning.
