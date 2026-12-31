# ADR 0001 · Local control plane, SQLite migrations, and Gujarati FTS5

- **Status:** Accepted for M1/M6 synthetic core (31 December 2026)
- **Requirements:** SEC, B13, M1-01..M1-06b, M6, M6b
- **References:** `reference/kit/MIKASA.md` §§07–08, 12–13, 15, 18; `DECISIONS.md` D06–D07

## Context

The immutable kit contracts (`reference/kit/contracts/schema.sql`, `openapi.yaml`, `event.schema.json`) establish design prototypes but omit service budget-cap ceilings (`50,000` paise), immutable dispatch/approval evidence, `control_state` emergency-stop durability, per-event SSE cursors, `SEC-02` revocation/tombstone enforcement, and Gujarati combining-mark FTS5 safety.

## Decision

1. **Modular monolith in `brain/`:** Pure inward-facing policy (`brain/policy.py`), strict Pydantic v2 registry & DAG validator (`brain/registry.py`), transactional scheduler (`brain/scheduler.py`), deterministic EN/HI/GU fast router (`brain/router.py`), loopback-only inference adapter (`brain/inference.py`), auth port (`brain/auth.py`), pairing contract (`brain/pairing.py`), loopback FastAPI control plane (`brain/api.py`), offline CLI (`brain/cli.py`), memory lifecycle (`brain/memory.py`), isolated learning/eval/feedback (`brain/learning.py`), connector mocks (`brain/integrations.py`), perception contracts (`brain/perception.py`), and local P1/P2 tools (`brain/tools_local.py`). Zero new third-party dependencies beyond already-installed `fastapi`, `pydantic`, `uvicorn`, `httpx`, `psutil`, and `PyYAML`.
2. **Additive SQLite migrations `0001`–`0006`:** Preserve `schema.sql` byte-for-byte. Execute every migration inside `BEGIN IMMEDIATE` with SHA-256 checksum tracking (`brain/storage.py`).
3. **Rollback journaling (`DELETE`), NOT WAL:** Installed Python 3.11.9 ships SQLite `3.45.1`, below the `3.51.3` WAL-reset fix cited in `reference/kit/MIKASA.md §08`. Enable `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`, and `PRAGMA secure_delete=ON`.
4. **Gujarati-safe FTS5 tokenizer:** Measured default `unicode61` splits Gujarati combining marks (`Mc`/`Mn`), causing false positives (`કાલે` matched `કિલે`/`કોલે`). Use `tokenize="unicode61 remove_diacritics 0 categories 'L* N* M*'"` with NFC normalization and quoted `AND`-default queries.
5. **Hard isolation for learning:** `brain/learning.py` imports no executor, scheduler, API, inference, OS, or network modules (enforced by AST unit test).

## Consequences & revisit triggers

- Positive: Zero idle microservices, atomic local durability, zero paid operating cost, reproducible CI on Linux and Windows.
- Negative / open gates: Stdlib `sqlite3` is unencrypted at rest (synthetic fixtures only until SQLCipher + FTS5 is verified); `SyntheticLocalAuthAdapter` is disabled by default in `brain/cli.py serve` until mTLS + OS-protected keys are integrated.
- Revisit WAL only after upgrading to SQLite ≥ `3.51.3`. Revisit Postgres only if measured concurrent write contention or retrieval SLOs fail.
