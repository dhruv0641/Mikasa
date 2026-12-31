# Incident Response, Emergency Stop, and Recovery Runbook

## 1. Immediate offline emergency stop

Works even when the API server, Dell network, or internet is down:

```powershell
python -B -m brain.cli stop --db <path-to-db> --reason <opaque-reason-code> --actor <owner-id>
```

Effects committed inside a single SQLite `BEGIN IMMEDIATE` transaction:
- Persists `control_state.stopped = 1`.
- Cancels all pre-stop `waiting` and `approved` tasks.
- Releases pre-dispatch `leased` tasks back to `ready` (blocked while `stopped = 1`) and bumps `fence`.
- Preserves `dispatched` / `unknown` effects for manual reconciliation (never blinds retries).
- Appends an immutable record to `control_state_audit`.

From the dashboard (`http://127.0.0.1:8088`), click **Emergency Stop** (`POST /v1/stop`). If acknowledgement fails or times out, treat status as **UNACKNOWLEDGED** and run the offline CLI command above.

## 2. Device revocation and secret rotation

1. Set `revoked_ms` on the compromised `device` row (blocks all subsequent scheduler/API reads, leases, approvals, cancellations, and event streams).
2. In `LocalPairingService`, call `revoke_device(device_id)` to terminate all active sessions immediately.
3. Rotate any affected OS-protected credentials outside Git and outside prompts/logs.

## 3. Reconciling uncertain (`unknown`) effects

Never automatically retry a task in `unknown` state. Inspect the real destination out-of-band, then record the verified outcome:

```powershell
python -B -m brain.cli reconcile --db <path-to-db> --task <task-id> --effect <effect-id> --state verified --receipt <opaque-receipt-ref>
```

Or mark `--state failed` if confirmed not executed. `reconcile_unknown` refuses `verified` if sibling effects on the same task remain `dispatched` or `unknown`.

## 4. Verified backup and restore with tombstone replay

Snapshots produced by `ops/backup_restore.py` are **unencrypted** at rest and are for synthetic data only until SQLCipher is integrated.

1. Create a consistent snapshot via SQLite Online Backup API: `create_snapshot(src_db, dst_dir, now_ms=...)`.
2. Verify SHA-256 manifest checksum and byte size BEFORE creating the restore target.
3. Restore via `verify_and_restore(snapshot_path, manifest_path, new_target_path, external_tombstones, now_ms=...)`:
   - Refuses to overwrite an existing `restore_target`.
   - Quarantines `memory_restore_state` (`'quarantined'`) before running integrity, schema-migration, and tombstone checks.
   - Replays every tombstone, deletes matching `memory_fts` and `learning` rows, verifies zero resurrections, and only then sets `state = 'ready'`.
   - Any post-copy failure leaves `restore_target` quarantined and raises `SnapshotIntegrityError` / `RestoreVerificationError`.

## 5. Paid-route freeze

Keep `budget.cap = 0` (default) and `ToolSpec.cost_paise = 0`. Never enable paid fallback automatically. Any future approved paid provider requires separate owner authorization, provider-side caps, and atomic reservation enforcement.
