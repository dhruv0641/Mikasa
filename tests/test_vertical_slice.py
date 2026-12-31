"""End-to-end synthetic vertical slice tests across MIKASA core modules."""

import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from brain.api import create_app
from brain.auth import SyntheticLocalAuthAdapter
from brain.cli import main as cli_main
from brain.memory import (
    configure_memory_connection,
    export_tombstones,
    get_memory,
    revoke_memory,
    search_memory,
    write_memory,
)
from brain.policy import PolicyContext
from brain.registry import ActionPlan, PlanStep, build_synthetic_registry, validate_plan
from brain.router import route_intent
from brain.scheduler import (
    configure_connection,
    lease_next,
    mark_dispatched,
    prepare_effect,
    record_outcome,
)
from brain.storage import apply_migrations
from ops.backup_restore import create_snapshot, verify_and_restore

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = ROOT / "reference" / "kit" / "contracts" / "schema.sql"
MIGRATIONS = ROOT / "migrations"


class VerticalSliceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_dir = Path(self.tmp.name)
        self.db_path = self.tmp_dir / "mikasa.sqlite3"

        self.device_id = str(uuid4())
        self.session_id = str(uuid4())
        self.token = "synthetic-slice-token-only"
        self.now_ms = 1_800_000_000_000

        rc = cli_main(["init-db", "--db", str(self.db_path)])
        self.assertEqual(rc, 0)

        conn = sqlite3.connect(str(self.db_path))
        configure_connection(conn)
        conn.execute(
            "INSERT INTO device(id, key_ref, revoked_ms, policy_version) VALUES (?, ?, NULL, 1)",
            (self.device_id, "key-slice-1"),
        )
        conn.execute(
            "INSERT INTO source(id, origin_ref, observed_ms, allow_store, allow_train, expires_ms) "
            "VALUES ('src-gu', 'device:phone', ?, 1, 0, NULL)",
            (self.now_ms,),
        )
        conn.commit()
        conn.close()

        self.auth = SyntheticLocalAuthAdapter(
            tokens={self.token: (self.device_id, self.session_id)},
            allow_synthetic_auth=True,
        )
        self.headers = {
            "X-Mikasa-Device-Id": self.device_id,
            "Authorization": f"Bearer {self.token}",
        }

    def test_multilingual_alarm_slice_through_api_scheduler_executor_memory_and_restore(self):
        # 1. Deterministic fast-path routing across EN, HI, GU, mixed, romanized.
        prompts = (
            "Set an alarm for tomorrow at 7 am.",
            "कल सुबह सात बजे का अलार्म लगाओ।",
            "કાલે સવારે સાત વાગ્યાનું એલાર્મ મૂકજે.",
            "કાલે morning सात बजे alarm set કરજે.",
            "Kale savare saat vage alarm mukje.",
        )
        for p in prompts:
            route = route_intent(p)
            self.assertEqual(route.intent, "alarm")
            self.assertEqual(route.op, "alarm.set")
            self.assertFalse(route.requires_model)
            self.assertFalse(route.blocked)

        # 2. Submit through loopback FastAPI with server-side policy context.
        app = create_app(
            db_path=self.db_path,
            auth_port=self.auth,
            policy_context_provider=lambda _p, _op, _t: {
                "scope_valid": True,
                "destination_authorized": True,
                "target_current": True,
                "standing_rule_valid": True,
            },
            clock_ms=lambda: self.now_ms,
        )
        client = TestClient(app)
        idem = str(uuid4())
        args_ref = str(uuid4())
        resp = client.post(
            "/v1/tasks",
            headers={**self.headers, "Idempotency-Key": idem},
            json={
                "target": self.device_id,
                "op": "alarm.set",
                "args_ref": args_ref,
                "deadline_ms": self.now_ms + 60_000,
            },
        )
        self.assertEqual(resp.status_code, 202)
        task_id = resp.json()["id"]
        self.assertEqual(resp.json()["state"], "ready")

        # 3. Lease, validate plan, execute synthetic tool + verify readback.
        conn = sqlite3.connect(str(self.db_path))
        try:
            configure_connection(conn)
            leased = lease_next(conn, worker_id="w-slice", now_ms=self.now_ms + 10)
            self.assertIsNotNone(leased)
            self.assertEqual(leased.task_id, task_id)

            tools, agents, executor = build_synthetic_registry()
            pctx = PolicyContext(
                authenticated=True,
                policy_current=True,
                scope_valid=True,
                target_current=True,
                standing_rule_valid=True,
                destination_authorized=True,
                emergency_stopped=False,
                device_revoked=False,
                now_ms=self.now_ms + 10,
                expires_at_ms=self.now_ms + 60_000,
            )
            plan = ActionPlan(
                steps=[
                    PlanStep(
                        step_id="s1",
                        depends_on=[],
                        tool_id="alarm.set",
                        tool_version=1,
                        agent_id="executor",
                        args={
                            "alarm_id": str(uuid4()),
                            "label": "Morning alarm",
                            "trigger_at_ms": self.now_ms + 3_600_000,
                        },
                        timeout_ms=5000,
                    )
                ]
            )
            validated = validate_plan(plan, tools, agents, pctx)
            step = validated.steps["s1"]
            digest = hashlib.sha256(
                json.dumps(
                    {"step_id": step.step_id, "tool_id": step.tool_id, "args": dict(step.args)},
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest()
            effect_id = prepare_effect(
                conn,
                task_id=task_id,
                fence=leased.fence,
                step=1,
                target_digest=digest,
                now_ms=self.now_ms + 20,
            )
            mark_dispatched(
                conn,
                task_id=task_id,
                fence=leased.fence,
                effect_id=effect_id,
                now_ms=self.now_ms + 25,
            )
            result = executor.execute(validated.steps["s1"], effect_key=effect_id)
            receipt = executor.verify_effect(effect_id, result.receipt_digest)
            self.assertTrue(receipt.verified)
            record_outcome(
                conn,
                task_id=task_id,
                fence=leased.fence,
                effect_id=effect_id,
                outcome="verified",
                now_ms=self.now_ms + 30,
                receipt_ref=effect_id,
            )
            self.assertIsNotNone(result)
        finally:
            conn.close()

        # 4. Read back verified status + SSE events v1 envelope.
        got = client.get(f"/v1/tasks/{task_id}", headers=self.headers)
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.json()["state"], "verified")

        sse = client.get("/v1/events?after=0&max_events=10", headers=self.headers)
        self.assertEqual(sse.status_code, 200)
        self.assertIn("task.verified", sse.text)

        # 5. Store Gujarati memory, snapshot, revoke, restore + replay tombstones.
        mconn = sqlite3.connect(str(self.db_path))
        try:
            configure_memory_connection(mconn)
            mem = write_memory(
                mconn,
                source_id="src-gu",
                kind="preference",
                scope="private",
                subject_ref="user:owner",
                predicate="alarm_time",
                value="07:00_ist",
                display_text="કાલે સવારે સાત વાગ્યે એલાર્મ",
                now_ms=self.now_ms + 50,
                confidence="confirmed",
                preference_origin="explicit",
            )
            hits = search_memory(mconn, "સાત વાગ્યે", now_ms=self.now_ms + 60)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0].id, mem.record.id)
        finally:
            mconn.close()

        snap_dir = self.tmp_dir / "snaps"
        manifest = create_snapshot(self.db_path, snap_dir, now_ms=self.now_ms + 70)

        mconn = sqlite3.connect(str(self.db_path))
        try:
            configure_memory_connection(mconn)
            revoke_memory(mconn, mem.record.id, reason_code="owner_erasure", now_ms=self.now_ms + 80)
            tombstones = export_tombstones(mconn)
            self.assertEqual(len(tombstones), 1)
        finally:
            mconn.close()

        restored_path = self.tmp_dir / "restored.sqlite3"
        report = verify_and_restore(
            manifest.snapshot_path,
            manifest.manifest_path,
            restored_path,
            tombstones,
            now_ms=self.now_ms + 90,
        )
        self.assertEqual(report.integrity_check, "ok")
        self.assertEqual(report.memory_restore_state, "ready")

        rconn = sqlite3.connect(str(restored_path))
        try:
            configure_memory_connection(rconn)
            self.assertIsNone(get_memory(rconn, mem.record.id, now_ms=self.now_ms + 100))
            self.assertEqual(search_memory(rconn, "સાત વાગ્યે", now_ms=self.now_ms + 100), [])
        finally:
            rconn.close()

        # 6. Emergency stop blocks new admissions immediately.
        stop_resp = client.post("/v1/stop", headers=self.headers)
        self.assertEqual(stop_resp.status_code, 202)
        self.assertTrue(stop_resp.json()["stopped"])
        blocked = client.post(
            "/v1/tasks",
            headers={**self.headers, "Idempotency-Key": str(uuid4())},
            json={
                "target": self.device_id,
                "op": "research.lookup",
                "args_ref": str(uuid4()),
                "deadline_ms": self.now_ms + 60_000,
            },
        )
        self.assertEqual(blocked.status_code, 503)


if __name__ == "__main__":
    unittest.main()
