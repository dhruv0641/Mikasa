from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from brain.policy import Decision, PolicyContext, Reason
from brain.registry import (
    ActionPlan,
    PlanStep,
    SyntheticTimeoutError,
    build_synthetic_registry,
    validate_plan,
)
from brain.scheduler import (
    AlreadyDispatchedError,
    ApprovalConflictError,
    DeviceAuthError,
    IdempotencyConflictError,
    InvalidStateError,
    NotFoundError,
    PolicyDeniedError,
    PolicyVersionMismatchError,
    StaleFenceError,
    StoppedError,
    admit_task,
    cancel_task,
    configure_connection,
    decide_approval,
    get_health,
    get_task,
    lease_next,
    mark_dispatched,
    prepare_effect,
    read_events_after,
    reconcile_unknown,
    record_outcome,
    recover_on_start,
    renew_lease,
    resume_after_stop,
    trigger_stop,
)
from brain.storage import apply_migrations

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SQL = ROOT / "reference" / "kit" / "contracts" / "schema.sql"
MIGRATIONS_DIR = ROOT / "migrations"
_EVENT_KEYS = {"v", "id", "task", "seq", "origin", "kind", "time_ms", "code", "policy_version"}
_VALID_KINDS = {
    "task.accepted",
    "task.waiting",
    "effect.dispatched",
    "effect.unknown",
    "task.verified",
    "task.failed",
    "task.cancelled",
    "task.expired",
}
_VALID_CODES = {
    "ok",
    "policy",
    "unavailable",
    "approval",
    "uncertain",
    "expired",
    "cancelled",
    "unverified",
    "budget",
}
_DIGEST_A = "a" * 64
_DIGEST_C = "c" * 64
_DIGEST_D = "d" * 64
_DIGEST_E = "e" * 64


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "control.db"
        self.conn = self._open_db(initialize=True)
        self.dev1 = str(uuid4())
        self.dev2 = str(uuid4())
        self.revoked = str(uuid4())
        self.target = str(uuid4())
        self.conn.execute(
            "INSERT INTO device(id, key_ref, revoked_ms, policy_version) VALUES (?, ?, NULL, 1)",
            (self.dev1, "key-1"),
        )
        self.conn.execute(
            "INSERT INTO device(id, key_ref, revoked_ms, policy_version) VALUES (?, ?, NULL, 1)",
            (self.dev2, "key-2"),
        )
        self.conn.execute(
            "INSERT INTO device(id, key_ref, revoked_ms, policy_version) VALUES (?, ?, 500, 1)",
            (self.revoked, "key-revoked"),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmpdir.cleanup()

    def _open_db(self, *, initialize: bool = False) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        configure_connection(conn)
        if initialize:
            conn.executescript(SCHEMA_SQL.read_text(encoding="utf-8"))
            apply_migrations(conn, MIGRATIONS_DIR)
        return conn

    def _admit(
        self,
        op: str = "app.open",
        *,
        device_id: str | None = None,
        key: str | None = None,
        **kw,
    ):
        kw.setdefault("scope_valid", True)
        kw.setdefault("destination_authorized", True)
        kw.setdefault("target_current", True)
        return admit_task(
            self.conn,
            device_id=device_id or self.dev1,
            request_key=key or str(uuid4()),
            target=kw.pop("target", self.target),
            op=op,
            args_ref=kw.pop("args_ref", str(uuid4())),
            deadline_ms=kw.pop("deadline_ms", 100_000),
            policy_version=kw.pop("policy_version", 1),
            now_ms=kw.pop("now_ms", 1_000),
            **kw,
        )

    def test_migrations_and_immutability_triggers(self):
        versions = [
            row[0]
            for row in self.conn.execute("SELECT version FROM schema_migration ORDER BY version")
        ]
        expected = sorted(p.stem.split("_", 1)[0] for p in MIGRATIONS_DIR.glob("*.sql"))
        self.assertEqual(versions, expected)
        self.assertTrue({"0001", "0002", "0003", "0004", "0005"}.issubset(versions))
        apply_migrations(self.conn, MIGRATIONS_DIR)

        adm = self._admit("file.write")
        for sql, params in (
            ("UPDATE task_request SET plan_digest = 'tampered' WHERE task_id = ?", (adm.task_id,)),
            ("DELETE FROM task_request WHERE task_id = ?", (adm.task_id,)),
            ("UPDATE event SET kind = 'task.verified'", ()),
            ("DELETE FROM event", ()),
            ("UPDATE event_log SET origin = 'tampered'", ()),
            ("DELETE FROM event_log", ()),
            ("UPDATE approval SET digest = 'tampered' WHERE id = ?", (adm.approval_id,)),
            ("DELETE FROM approval WHERE id = ?", (adm.approval_id,)),
            ("UPDATE control_state SET policy_version = 0 WHERE id = 1", ()),
            ("UPDATE control_state SET next_event_cursor = 0 WHERE id = 1", ()),
            ("UPDATE task SET state = 'approved' WHERE id = ?", (adm.task_id,)),
        ):
            with self.subTest(sql=sql):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.conn.execute(sql, params)
                self.conn.rollback()

    def test_approval_decision_sql_integrity_trigger(self):
        adm = self._admit("file.write", now_ms=1_000, deadline_ms=5_000)
        # Approval expires_ms must be capped at deadline_ms (5_000 < 61_000).
        expires_ms = self.conn.execute(
            "SELECT expires_ms FROM approval WHERE id = ?", (adm.approval_id,)
        ).fetchone()[0]
        self.assertEqual(expires_ms, 5_000)

        for device_id, digest, decided_ms in (
            (self.dev2, adm.request_digest, 2_000),
            (self.dev1, "f" * 64, 2_000),
            (self.dev1, adm.request_digest, 5_000),
        ):
            with self.subTest(device_id=device_id, decided_ms=decided_ms):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.conn.execute(
                        "INSERT INTO approval_decision(approval_id, device, decision, digest, assertion_ref, decided_ms) "
                        "VALUES (?, ?, 'approve', ?, ?, ?)",
                        (adm.approval_id, device_id, digest, str(uuid4()), decided_ms),
                    )
                self.conn.rollback()

    def test_atomic_admission_rollback_on_outbox_failure(self):
        self.conn.execute(
            "CREATE TRIGGER fail_outbox BEFORE INSERT ON outbox "
            "BEGIN SELECT RAISE(ABORT, 'injected failure'); END"
        )
        self.conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self._admit("file.write")

        for table in ("task", "task_request", "approval", "event", "event_log", "outbox"):
            count = self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            self.assertEqual(count, 0, f"expected 0 rows in {table}")
        next_cursor = self.conn.execute(
            "SELECT next_event_cursor FROM control_state WHERE id = 1"
        ).fetchone()[0]
        self.assertEqual(next_cursor, 1)

    def test_fail_closed_defaults_and_pre_replay_alias_checks(self):
        # Omitted flags default to False (default-deny).
        with self.assertRaises(PolicyDeniedError) as cm:
            admit_task(
                self.conn,
                device_id=self.dev1,
                request_key=str(uuid4()),
                target=self.target,
                op="app.open",
                args_ref=str(uuid4()),
                deadline_ms=100_000,
                policy_version=1,
                now_ms=1_000,
            )
        self.assertIs(cm.exception.decision, Decision.DENY)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM task").fetchone()[0], 0)

        key = str(uuid4())
        args_ref = str(uuid4())
        first = self._admit("app.open", key=key, args_ref=args_ref, target_hint="notes.app")
        self.assertFalse(first.replayed)

        # Prohibited target or target_hint blocks BEFORE replay lookup.
        with self.assertRaises(PolicyDeniedError) as cm2:
            self._admit("app.open", key=key, args_ref=args_ref, target="upi://pay")
        self.assertIs(cm2.exception.decision, Decision.BLOCK)

        with self.assertRaises(PolicyDeniedError) as cm3:
            self._admit("app.open", key=key, args_ref=args_ref, target_hint="upi://pay")
        self.assertIs(cm3.exception.decision, Decision.BLOCK)

        # Benign changed target_hint with same request_key triggers idempotency conflict.
        with self.assertRaises(IdempotencyConflictError):
            self._admit("app.open", key=key, args_ref=args_ref, target_hint="calc.app")

    def test_idempotent_replay_and_conflict(self):
        key = str(uuid4())
        args_ref = str(uuid4())
        first = self._admit("app.open", key=key, args_ref=args_ref)
        self.assertFalse(first.replayed)
        self.assertEqual(first.state, "ready")

        replay = self._admit("app.open", key=key, args_ref=args_ref)
        self.assertTrue(replay.replayed)
        self.assertEqual(replay.task_id, first.task_id)
        self.assertEqual(replay.cursor, first.cursor)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM event").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 1)

        with self.assertRaises(IdempotencyConflictError):
            self._admit("app.open", key=key, args_ref=str(uuid4()))

    def test_denied_blocked_and_auth_checks_write_zero_rows(self):
        with self.assertRaises(PolicyDeniedError) as cm:
            self._admit("purchase")
        self.assertIs(cm.exception.decision, Decision.BLOCK)
        self.assertIs(cm.exception.reason, Reason.ACTION_BLOCKED)

        with self.assertRaises(PolicyDeniedError) as cm2:
            self._admit("app.open", target_hint="upi://pay")
        self.assertIs(cm2.exception.decision, Decision.BLOCK)

        with self.assertRaises(PolicyDeniedError) as cm3:
            self._admit("unknown.op")
        self.assertIs(cm3.exception.decision, Decision.DENY)

        with self.assertRaises(PolicyDeniedError) as cm4:
            self._admit("app.open", now_ms=5_000, deadline_ms=5_000)
        self.assertIs(cm4.exception.reason, Reason.REQUEST_EXPIRED)

        with self.assertRaises(DeviceAuthError):
            self._admit("app.open", device_id=self.revoked)
        with self.assertRaises(DeviceAuthError):
            self._admit("app.open", device_id=str(uuid4()))
        with self.assertRaises(PolicyVersionMismatchError):
            self._admit("app.open", policy_version=2)

        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM task").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM event").fetchone()[0], 0)

    def test_priority_order_lease_reclaim_renew_and_stale_fence(self):
        normal = self._admit("app.open", now_ms=1_000)
        urgent = self._admit("reminder.set", now_ms=1_100, standing_rule_valid=True)

        first = lease_next(self.conn, worker_id="w1", now_ms=2_000, lease_ms=5_000)
        self.assertIsNotNone(first)
        self.assertEqual(first.task_id, urgent.task_id)
        self.assertEqual(first.priority, 1)
        self.assertEqual(first.fence, 1)

        new_expiry = renew_lease(
            self.conn, task_id=first.task_id, fence=1, worker_id="w1", now_ms=3_000, renew_ms=4_000
        )
        self.assertEqual(new_expiry, 7_000)

        with self.assertRaises(StaleFenceError):
            renew_lease(self.conn, task_id=first.task_id, fence=1, worker_id="w2", now_ms=3_500)

        reclaimed = lease_next(self.conn, worker_id="w2", now_ms=8_000, lease_ms=5_000)
        self.assertEqual(reclaimed.task_id, urgent.task_id)
        self.assertEqual(reclaimed.fence, 3)

        with self.assertRaises(StaleFenceError):
            prepare_effect(
                self.conn,
                task_id=first.task_id,
                fence=1,
                step=1,
                target_digest=_DIGEST_A,
                now_ms=8_100,
            )

        second = lease_next(self.conn, worker_id="w2", now_ms=8_100, lease_ms=5_000)
        self.assertEqual(second.task_id, normal.task_id)

    def test_revoked_device_and_bumped_policy_block_all_lifecycle_ops(self):
        adm = self._admit("app.open", now_ms=1_000)
        wait = self._admit("file.write", now_ms=1_000)
        leased = lease_next(self.conn, worker_id="w1", now_ms=1_500, lease_ms=5_000)
        eff_id = prepare_effect(
            self.conn,
            task_id=leased.task_id,
            fence=leased.fence,
            step=1,
            target_digest=_DIGEST_A,
            now_ms=1_600,
        )

        # Revoke device post-admission.
        self.conn.execute("UPDATE device SET revoked_ms = 2000 WHERE id = ?", (self.dev1,))
        self.conn.commit()
        self.assertIsNone(lease_next(self.conn, worker_id="w2", now_ms=2_000))
        with self.assertRaises(DeviceAuthError):
            renew_lease(self.conn, task_id=leased.task_id, fence=leased.fence, worker_id="w1", now_ms=2_000)
        with self.assertRaises(DeviceAuthError):
            prepare_effect(
                self.conn, task_id=leased.task_id, fence=leased.fence, step=2, target_digest=_DIGEST_C, now_ms=2_000
            )
        with self.assertRaises(DeviceAuthError):
            mark_dispatched(
                self.conn, task_id=leased.task_id, fence=leased.fence, effect_id=eff_id, now_ms=2_000
            )
        with self.assertRaises(DeviceAuthError):
            decide_approval(
                self.conn,
                approval_id=wait.approval_id,
                device_id=self.dev1,
                decision="approve",
                digest=wait.request_digest,
                assertion_ref=str(uuid4()),
                policy_version=1,
                now_ms=2_000,
            )
        with self.assertRaises(DeviceAuthError):
            get_task(self.conn, task_id=adm.task_id, device_id=self.dev1)
        with self.assertRaises(DeviceAuthError):
            cancel_task(self.conn, task_id=adm.task_id, device_id=self.dev1, now_ms=2_000)
        with self.assertRaises(DeviceAuthError):
            read_events_after(self.conn, device_id=self.dev1, after_cursor=0)

        # Unrevoke device and bump policy_version instead.
        self.conn.execute("UPDATE device SET revoked_ms = NULL, policy_version = 2 WHERE id = ?", (self.dev1,))
        self.conn.execute("UPDATE control_state SET policy_version = 2 WHERE id = 1")
        self.conn.commit()
        with self.assertRaises(PolicyVersionMismatchError):
            renew_lease(self.conn, task_id=leased.task_id, fence=leased.fence, worker_id="w1", now_ms=2_100)
        with self.assertRaises(PolicyVersionMismatchError):
            prepare_effect(
                self.conn, task_id=leased.task_id, fence=leased.fence, step=2, target_digest=_DIGEST_C, now_ms=2_100
            )
        with self.assertRaises(PolicyVersionMismatchError):
            mark_dispatched(
                self.conn, task_id=leased.task_id, fence=leased.fence, effect_id=eff_id, now_ms=2_100
            )
        with self.assertRaises(ApprovalConflictError):
            decide_approval(
                self.conn,
                approval_id=wait.approval_id,
                device_id=self.dev1,
                decision="approve",
                digest=wait.request_digest,
                assertion_ref=str(uuid4()),
                policy_version=1,
                now_ms=2_100,
            )

    def test_expired_lease_and_missing_approval_block_dispatch(self):
        self._admit("app.open", now_ms=1_000)
        leased = lease_next(self.conn, worker_id="w1", now_ms=2_000, lease_ms=1_000)
        eff_id = prepare_effect(
            self.conn,
            task_id=leased.task_id,
            fence=leased.fence,
            step=1,
            target_digest=_DIGEST_A,
            now_ms=2_500,
        )
        with self.assertRaises(StaleFenceError):
            prepare_effect(
                self.conn,
                task_id=leased.task_id,
                fence=leased.fence,
                step=2,
                target_digest=_DIGEST_C,
                now_ms=3_000,
            )
        with self.assertRaises(StaleFenceError):
            mark_dispatched(
                self.conn,
                task_id=leased.task_id,
                fence=leased.fence,
                effect_id=eff_id,
                now_ms=3_000,
            )

        # Unapproved ASK task forced into leased state via SQL still cannot dispatch.
        ask = self._admit("file.write", now_ms=1_000)
        self.conn.execute(
            "UPDATE task SET state = 'leased', lease_ms = 9000, fence = 1 WHERE id = ?",
            (ask.task_id,),
        )
        self.conn.commit()
        ask_eff = prepare_effect(
            self.conn,
            task_id=ask.task_id,
            fence=1,
            step=1,
            target_digest=_DIGEST_D,
            now_ms=2_000,
        )
        with self.assertRaises(ApprovalConflictError):
            mark_dispatched(
                self.conn,
                task_id=ask.task_id,
                fence=1,
                effect_id=ask_eff,
                now_ms=2_100,
            )

    def test_dispatch_outcomes_and_0003_trigger_compliance(self):
        for outcome in ("verified", "unknown", "failed"):
            with self.subTest(outcome=outcome):
                adm = self._admit("app.open", now_ms=1_000)
                leased = lease_next(self.conn, worker_id="w1", now_ms=2_000)
                eff_id = prepare_effect(
                    self.conn,
                    task_id=leased.task_id,
                    fence=leased.fence,
                    step=1,
                    target_digest=_DIGEST_D,
                    now_ms=2_050,
                )
                mark_dispatched(
                    self.conn,
                    task_id=leased.task_id,
                    fence=leased.fence,
                    effect_id=eff_id,
                    now_ms=2_100,
                )
                if outcome == "verified":
                    with self.assertRaises(ValueError):
                        record_outcome(
                            self.conn,
                            task_id=leased.task_id,
                            fence=leased.fence,
                            effect_id=eff_id,
                            outcome="verified",
                            now_ms=2_200,
                            receipt_ref=None,
                        )
                record_outcome(
                    self.conn,
                    task_id=leased.task_id,
                    fence=leased.fence,
                    effect_id=eff_id,
                    outcome=outcome,
                    now_ms=2_200,
                    receipt_ref="rcpt-1" if outcome == "verified" else None,
                )
                task = get_task(self.conn, task_id=adm.task_id, device_id=self.dev1)
                self.assertEqual(task["state"], outcome)
                eff_state = self.conn.execute(
                    "SELECT state FROM effect WHERE id = ?", (eff_id,)
                ).fetchone()[0]
                self.assertEqual(eff_state, outcome)

    def test_recover_on_start_and_reconcile_sibling_unknown(self):
        pre = self._admit("app.open", now_ms=1_000)
        lease_next(self.conn, worker_id="w1", now_ms=1_500, lease_ms=1_000)
        disp = self._admit("reminder.set", now_ms=1_000, standing_rule_valid=True)
        disp_lease = lease_next(self.conn, worker_id="w1", now_ms=1_600, lease_ms=1_000)
        eff1 = prepare_effect(
            self.conn,
            task_id=disp_lease.task_id,
            fence=disp_lease.fence,
            step=1,
            target_digest=_DIGEST_A,
            now_ms=1_650,
        )
        eff2 = prepare_effect(
            self.conn,
            task_id=disp_lease.task_id,
            fence=disp_lease.fence,
            step=2,
            target_digest=_DIGEST_C,
            now_ms=1_660,
        )
        mark_dispatched(
            self.conn,
            task_id=disp_lease.task_id,
            fence=disp_lease.fence,
            effect_id=eff1,
            now_ms=1_700,
        )
        # Transition sibling prepared effect to dispatched inside same state to test sibling guard.
        self.conn.execute("UPDATE effect SET state = 'dispatched' WHERE id = ?", (eff2,))
        self.conn.commit()

        tools, agents, executor = build_synthetic_registry()
        uid = str(uuid4())
        plan = ActionPlan(
            steps=[
                PlanStep(
                    step_id="s1",
                    tool_id="file.write",
                    tool_version=1,
                    agent_id="executor",
                    args={
                        "folder": "docs",
                        "file_ref": uid,
                        "content_digest": _DIGEST_A,
                        "byte_length": 4,
                    },
                    timeout_ms=1_000,
                )
            ]
        )
        ctx = PolicyContext(True, True, True, True, True, True, False, False, 1_000, 9_000)
        validated = validate_plan(plan, tools, agents, ctx)
        executor.return_timeout = True
        with self.assertRaises(SyntheticTimeoutError):
            executor.execute(validated.steps["s1"], effect_key=eff1, approved=True)

        rec = recover_on_start(self.conn, now_ms=5_000)
        self.assertEqual(rec["reclaimed"], [pre.task_id])
        self.assertEqual(rec["marked_unknown"], [disp.task_id])
        self.assertEqual(get_task(self.conn, task_id=disp.task_id, device_id=self.dev1)["state"], "unknown")

        # Cannot verify task while sibling effect eff2 remains unknown.
        with self.assertRaises(InvalidStateError):
            reconcile_unknown(
                self.conn,
                task_id=disp.task_id,
                effect_id=eff1,
                resolved_state="verified",
                receipt_ref=_DIGEST_A,
                now_ms=5_200,
            )

        # Single-effect task reconciles cleanly once readback succeeds.
        solo = self._admit("reminder.set", now_ms=1_000, standing_rule_valid=True, priority=3)
        pre_re_lease = lease_next(self.conn, worker_id="w2", now_ms=5_250, lease_ms=1_000)
        self.assertEqual(pre_re_lease.task_id, pre.task_id)
        solo_lease = lease_next(self.conn, worker_id="w2", now_ms=5_260, lease_ms=1_000)
        self.assertEqual(solo_lease.task_id, solo.task_id)
        solo_eff = prepare_effect(
            self.conn,
            task_id=solo_lease.task_id,
            fence=solo_lease.fence,
            step=1,
            target_digest=_DIGEST_A,
            now_ms=5_270,
        )
        mark_dispatched(
            self.conn,
            task_id=solo_lease.task_id,
            fence=solo_lease.fence,
            effect_id=solo_eff,
            now_ms=5_280,
        )
        recover_on_start(self.conn, now_ms=7_000)
        with self.assertRaises(ValueError):
            reconcile_unknown(
                self.conn,
                task_id=solo.task_id,
                effect_id=solo_eff,
                resolved_state="verified",
                receipt_ref=None,
                now_ms=7_100,
            )
        executor.effects[solo_eff] = _DIGEST_A
        rb = executor.verify_effect(solo_eff, _DIGEST_A)
        self.assertTrue(rb.verified)
        reconcile_unknown(
            self.conn,
            task_id=solo.task_id,
            effect_id=solo_eff,
            resolved_state="verified",
            receipt_ref=rb.observed_digest,
            now_ms=7_200,
        )
        self.assertEqual(get_task(self.conn, task_id=solo.task_id, device_id=self.dev1)["state"], "verified")

    def test_cancel_task_ownership_and_post_dispatch_rejection(self):
        adm = self._admit("app.open")
        with self.assertRaises(NotFoundError):
            cancel_task(self.conn, task_id=adm.task_id, device_id=self.dev2, now_ms=1_500)

        res = cancel_task(self.conn, task_id=adm.task_id, device_id=self.dev1, now_ms=1_500)
        self.assertEqual(res["state"], "cancelled")
        self.assertFalse(res["replayed"])
        replay = cancel_task(self.conn, task_id=adm.task_id, device_id=self.dev1, now_ms=1_600)
        self.assertTrue(replay["replayed"])

        disp = self._admit("app.open")
        leased = lease_next(self.conn, worker_id="w1", now_ms=2_000)
        eff_id = prepare_effect(
            self.conn,
            task_id=leased.task_id,
            fence=leased.fence,
            step=1,
            target_digest=_DIGEST_C,
            now_ms=2_050,
        )
        mark_dispatched(
            self.conn, task_id=leased.task_id, fence=leased.fence, effect_id=eff_id, now_ms=2_100
        )
        with self.assertRaises(AlreadyDispatchedError):
            cancel_task(self.conn, task_id=disp.task_id, device_id=self.dev1, now_ms=2_200)

        record_outcome(
            self.conn,
            task_id=leased.task_id,
            fence=leased.fence,
            effect_id=eff_id,
            outcome="failed",
            now_ms=2_300,
        )
        with self.assertRaises(InvalidStateError):
            cancel_task(self.conn, task_id=disp.task_id, device_id=self.dev1, now_ms=2_400)

    def test_decide_approval_checks_and_immutability(self):
        adm = self._admit("file.write", now_ms=1_000)
        self.assertEqual(adm.state, "waiting")
        self.assertIsNotNone(adm.approval_id)
        assertion = str(uuid4())

        with self.assertRaises(NotFoundError):
            decide_approval(
                self.conn,
                approval_id=adm.approval_id,
                device_id=self.dev2,
                decision="approve",
                digest=adm.request_digest,
                assertion_ref=assertion,
                policy_version=1,
                now_ms=2_000,
            )
        with self.assertRaises(ApprovalConflictError):
            decide_approval(
                self.conn,
                approval_id=adm.approval_id,
                device_id=self.dev1,
                decision="approve",
                digest="f" * 64,
                assertion_ref=assertion,
                policy_version=1,
                now_ms=2_000,
            )
        with self.assertRaises(ApprovalConflictError):
            decide_approval(
                self.conn,
                approval_id=adm.approval_id,
                device_id=self.dev1,
                decision="approve",
                digest=adm.request_digest,
                assertion_ref=assertion,
                policy_version=2,
                now_ms=2_000,
            )
        with self.assertRaises(ApprovalConflictError):
            decide_approval(
                self.conn,
                approval_id=adm.approval_id,
                device_id=self.dev1,
                decision="approve",
                digest=adm.request_digest,
                assertion_ref=assertion,
                policy_version=1,
                now_ms=61_000,
            )

        out = decide_approval(
            self.conn,
            approval_id=adm.approval_id,
            device_id=self.dev1,
            decision="approve",
            digest=adm.request_digest,
            assertion_ref=assertion,
            policy_version=1,
            now_ms=2_000,
        )
        self.assertEqual(out["state"], "approved")

        # approval.used_ms and approval_decision are both immutable once set.
        for sql, params in (
            ("UPDATE approval SET used_ms = 2500 WHERE id = ?", (adm.approval_id,)),
            ("UPDATE approval_decision SET decision = 'deny' WHERE approval_id = ?", (adm.approval_id,)),
            ("DELETE FROM approval_decision WHERE approval_id = ?", (adm.approval_id,)),
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute(sql, params)
            self.conn.rollback()

        with self.assertRaises(ApprovalConflictError):
            decide_approval(
                self.conn,
                approval_id=adm.approval_id,
                device_id=self.dev1,
                decision="deny",
                digest=adm.request_digest,
                assertion_ref=str(uuid4()),
                policy_version=1,
                now_ms=2_500,
            )

        adm2 = self._admit("mail.send", now_ms=2_000)
        with self.assertRaises(ApprovalConflictError):
            decide_approval(
                self.conn,
                approval_id=adm2.approval_id,
                device_id=self.dev1,
                decision="deny",
                digest=adm2.request_digest,
                assertion_ref=assertion,
                policy_version=1,
                now_ms=2_500,
            )

        denied = decide_approval(
            self.conn,
            approval_id=adm2.approval_id,
            device_id=self.dev1,
            decision="deny",
            digest=adm2.request_digest,
            assertion_ref=str(uuid4()),
            policy_version=1,
            now_ms=2_600,
        )
        self.assertEqual(denied["state"], "cancelled")

    def test_trigger_stop_revokes_approvals_audits_and_persists(self):
        adm = self._admit("app.open", now_ms=1_000, priority=1)
        wait_task = self._admit("file.write", now_ms=1_000)
        appr_task = self._admit("mail.send", now_ms=1_000, priority=3)
        decide_approval(
            self.conn,
            approval_id=appr_task.approval_id,
            device_id=self.dev1,
            decision="approve",
            digest=appr_task.request_digest,
            assertion_ref=str(uuid4()),
            policy_version=1,
            now_ms=1_200,
        )
        leased = lease_next(self.conn, worker_id="w1", now_ms=1_500)
        self.assertEqual(leased.task_id, adm.task_id)
        stop = trigger_stop(self.conn, reason="panic", now_ms=2_000, actor="owner")
        self.assertTrue(stop["stopped"])
        self.assertEqual(stop["cancelled_tasks"], 2)
        self.assertEqual(stop["released_tasks"], 1)
        self.assertEqual(get_task(self.conn, task_id=wait_task.task_id, device_id=self.dev1)["state"], "cancelled")
        self.assertEqual(get_task(self.conn, task_id=appr_task.task_id, device_id=self.dev1)["state"], "cancelled")

        # Audit table records stop and is immutable.
        audit = self.conn.execute(
            "SELECT action, actor, reason, at_ms FROM control_state_audit"
        ).fetchall()
        self.assertEqual(audit, [("stop", "owner", "panic", 2_000)])
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE control_state_audit SET reason = 'tampered'")
        self.conn.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM control_state_audit")
        self.conn.rollback()

        with self.assertRaises(StoppedError):
            prepare_effect(
                self.conn,
                task_id=leased.task_id,
                fence=leased.fence,
                step=1,
                target_digest=_DIGEST_E,
                now_ms=2_100,
            )

        # Pre-stop waiting approval cannot be approved while stopped.
        with self.assertRaises(StoppedError):
            decide_approval(
                self.conn,
                approval_id=wait_task.approval_id,
                device_id=self.dev1,
                decision="approve",
                digest=wait_task.request_digest,
                assertion_ref=str(uuid4()),
                policy_version=1,
                now_ms=2_100,
            )

        # Reopen SQLite file: stopped state persists.
        self.conn.close()
        self.conn = self._open_db(initialize=False)
        self.assertTrue(get_health(self.conn)["stopped"])
        with self.assertRaises(StoppedError):
            self._admit("app.open", now_ms=3_000)
        self.assertIsNone(lease_next(self.conn, worker_id="w2", now_ms=3_000))

        resume_after_stop(self.conn, now_ms=4_000, actor="owner", reason="owner_verified")
        self.assertFalse(get_health(self.conn)["stopped"])
        audit2 = self.conn.execute(
            "SELECT action, actor, reason, at_ms FROM control_state_audit ORDER BY id"
        ).fetchall()
        self.assertEqual(
            audit2,
            [("stop", "owner", "panic", 2_000), ("resume", "owner", "owner_verified", 4_000)],
        )
        # Verify released leased task can be re-leased with bumped fence.
        re_leased = lease_next(self.conn, worker_id="w2", now_ms=4_100)
        self.assertIsNotNone(re_leased)
        self.assertIn(re_leased.task_id, {adm.task_id, appr_task.task_id})

    def test_read_events_after_owner_isolation_and_gap(self):
        self._admit("app.open", device_id=self.dev1, now_ms=1_000)
        self._admit("app.open", device_id=self.dev2, now_ms=1_100)
        self._admit("file.write", device_id=self.dev1, now_ms=1_200)

        stream = read_events_after(self.conn, device_id=self.dev1, after_cursor=0)
        self.assertFalse(stream["gap"])
        self.assertEqual(stream["latest_cursor"], 3)
        self.assertEqual(stream["cursor"], 3)
        self.assertEqual(len(stream["events"]), 2)
        for ev in stream["events"]:
            self.assertEqual(set(ev.keys()), _EVENT_KEYS)
            self.assertEqual(ev["v"], 1)
            self.assertEqual(ev["origin"], self.dev1)
            self.assertIn(ev["kind"], _VALID_KINDS)
            self.assertIn(ev["code"], _VALID_CODES)
            self.assertEqual(ev["policy_version"], 1)

        gapped = read_events_after(self.conn, device_id=self.dev1, after_cursor=10)
        self.assertTrue(gapped["gap"])
        self.assertEqual(gapped["events"], [])


if __name__ == "__main__":
    unittest.main()
