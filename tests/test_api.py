import asyncio
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from brain.api import _BodyLimitMiddleware, create_app
from brain.auth import SyntheticLocalAuthAdapter
from brain.cli import main as cli_main
from brain.scheduler import (
    configure_connection,
    get_task,
    lease_next,
    mark_dispatched,
    prepare_effect,
    record_outcome,
)
from brain.storage import apply_migrations

_ROOT = Path(__file__).resolve().parents[1]
_SCHEMA_SQL = _ROOT / "reference" / "kit" / "contracts" / "schema.sql"
_MIGRATIONS_DIR = _ROOT / "migrations"
_EVENT_KEYS = {"v", "id", "task", "seq", "origin", "kind", "time_ms", "code", "policy_version"}
_DIGEST_A = "a" * 64
_DIGEST_B = "b" * 64


def _parse_sse(raw: str) -> list[tuple[str, str, dict]]:
    frames: list[tuple[str, str, dict]] = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = ""
        event_id = ""
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[7:]
            elif line.startswith("id: "):
                event_id = line[4:]
            elif line.startswith("data: "):
                data_line = line[6:]
        frames.append((event_name, event_id, json.loads(data_line)))
    return frames


class ApiAndCliTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "mikasa.db"
        conn = sqlite3.connect(str(self.db_path), isolation_level=None)
        try:
            configure_connection(conn)
            conn.executescript(_SCHEMA_SQL.read_text(encoding="utf-8"))
            apply_migrations(conn, _MIGRATIONS_DIR)
            self.dev1 = str(uuid4())
            self.dev2 = str(uuid4())
            self.dev_revoked = str(uuid4())
            conn.executemany(
                "INSERT INTO device(id, key_ref, revoked_ms, policy_version) VALUES (?, ?, ?, ?)",
                [
                    (self.dev1, "key-1", None, 1),
                    (self.dev2, "key-2", None, 1),
                    (self.dev_revoked, "key-3", 500, 1),
                ],
            )
        finally:
            conn.close()

        self.now = 1_000
        self.auth = SyntheticLocalAuthAdapter(
            {
                "tok-dev1": (self.dev1, "sess-1"),
                "tok-dev2": (self.dev2, "sess-2"),
                "tok-rev": (self.dev_revoked, "sess-3"),
            },
            allow_synthetic_auth=True,
        )
        self.flags = {
            "scope_valid": True,
            "destination_authorized": True,
            "target_current": True,
            "standing_rule_valid": True,
        }
        self.app = create_app(
            db_path=self.db_path,
            auth_port=self.auth,
            policy_context_provider=lambda _p, _op, _t: dict(self.flags),
            clock_ms=lambda: self.now,
            max_body_bytes=16_384,
        )
        self.client = TestClient(self.app)
        self.h1 = {"X-Mikasa-Device-Id": self.dev1, "Authorization": "Bearer tok-dev1"}
        self.h2 = {"X-Mikasa-Device-Id": self.dev2, "Authorization": "Bearer tok-dev2"}
        self.h_rev = {
            "X-Mikasa-Device-Id": self.dev_revoked,
            "Authorization": "Bearer tok-rev",
        }

    def tearDown(self):
        self.tmpdir.cleanup()

    def _task_body(self, op: str = "app.open", deadline_ms: int = 5_000, **extra) -> dict:
        body = {
            "target": str(uuid4()),
            "op": op,
            "args_ref": str(uuid4()),
            "deadline_ms": deadline_ms,
        }
        body.update(extra)
        return body

    def _open_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), isolation_level=None)
        configure_connection(conn)
        return conn

    def test_create_app_rejects_invalid_auth_port(self):
        with self.assertRaises(TypeError):
            create_app(db_path=self.db_path, auth_port=object())  # type: ignore[arg-type]

    def test_health_unauthenticated_minimal_and_authenticated_aggregate(self):
        unauth = self.client.get("/v1/health")
        self.assertEqual(unauth.status_code, 200)
        self.assertEqual(unauth.json(), {"status": "ok", "db_ok": True})

        bad_auth = self.client.get("/v1/health", headers=self.h_rev)
        self.assertEqual(bad_auth.status_code, 403)

        auth_resp = self.client.get("/v1/health", headers=self.h1)
        self.assertEqual(auth_resp.status_code, 200)
        data = auth_resp.json()
        self.assertEqual(
            set(data.keys()),
            {"status", "stopped", "policy_version", "queue_depth", "unknown_count", "latest_cursor"},
        )
        self.assertEqual(data["status"], "ok")
        self.assertFalse(data["stopped"])
        self.assertEqual(data["queue_depth"], 0)

    def test_tasks_create_replay_conflict_validation_auth_and_body_cap(self):
        idem = str(uuid4())
        body = self._task_body("app.open")
        headers = {**self.h1, "Idempotency-Key": idem}

        created = self.client.post("/v1/tasks", json=body, headers=headers)
        self.assertEqual(created.status_code, 202)
        payload = created.json()
        self.assertEqual(set(payload.keys()), {"id", "state", "policy_version"})
        self.assertEqual(payload["state"], "ready")
        self.assertEqual(payload["policy_version"], 1)
        task_id = payload["id"]

        # Exact replay returns same task id.
        replay = self.client.post("/v1/tasks", json=body, headers=headers)
        self.assertEqual(replay.status_code, 202)
        self.assertEqual(replay.json()["id"], task_id)

        # Replay with changed digest -> 409.
        conflict = self.client.post(
            "/v1/tasks",
            json={**body, "deadline_ms": 6_000},
            headers=headers,
        )
        self.assertEqual(conflict.status_code, 409)

        # Extra caller-supplied policy fields rejected -> 422.
        for bad_body in (
            self._task_body(authenticated=True),
            self._task_body(scope_valid=True),
            self._task_body(standing_rule_valid=True),
            self._task_body(deadline_ms="5000"),
            self._task_body(deadline_ms=True),
            self._task_body(op="purchase"),
        ):
            with self.subTest(bad_body=bad_body):
                r = self.client.post(
                    "/v1/tasks",
                    json=bad_body,
                    headers={**self.h1, "Idempotency-Key": str(uuid4())},
                )
                self.assertEqual(r.status_code, 422)

        # Missing/bad Idempotency-Key -> 422.
        self.assertEqual(
            self.client.post("/v1/tasks", json=body, headers=self.h1).status_code, 422
        )

        # Revoked device -> 403.
        self.assertEqual(
            self.client.post(
                "/v1/tasks",
                json=body,
                headers={**self.h_rev, "Idempotency-Key": str(uuid4())},
            ).status_code,
            403,
        )

        # Policy deny when scope_valid=False -> 403.
        self.flags["scope_valid"] = False
        denied = self.client.post(
            "/v1/tasks",
            json=self._task_body("app.open"),
            headers={**self.h1, "Idempotency-Key": str(uuid4())},
        )
        self.assertEqual(denied.status_code, 403)
        self.flags["scope_valid"] = True

        # Body > 16 KiB -> 413.
        oversized = '{"pad":"' + ("x" * 17_000) + '"}'
        too_big = self.client.post(
            "/v1/tasks",
            content=oversized,
            headers={**headers, "Content-Type": "application/json"},
        )
        self.assertEqual(too_big.status_code, 413)

        # GET owner succeeds, cross-device gets 404.
        self.assertEqual(self.client.get(f"/v1/tasks/{task_id}", headers=self.h1).status_code, 200)
        self.assertEqual(self.client.get(f"/v1/tasks/{task_id}", headers=self.h2).status_code, 404)

    def test_cancel_pre_dispatch_202_and_post_dispatch_409(self):
        r1 = self.client.post(
            "/v1/tasks",
            json=self._task_body("app.open"),
            headers={**self.h1, "Idempotency-Key": str(uuid4())},
        )
        t1 = r1.json()["id"]
        c1 = self.client.delete(f"/v1/tasks/{t1}", headers=self.h1)
        self.assertEqual(c1.status_code, 202)
        self.assertEqual(c1.json()["state"], "cancelled")

        r2 = self.client.post(
            "/v1/tasks",
            json=self._task_body("app.open"),
            headers={**self.h1, "Idempotency-Key": str(uuid4())},
        )
        t2 = r2.json()["id"]
        conn = self._open_conn()
        try:
            leased = lease_next(conn, worker_id="w1", now_ms=self.now)
            assert leased is not None and leased.task_id == t2
            eff_id = prepare_effect(
                conn,
                task_id=t2,
                fence=leased.fence,
                step=1,
                target_digest=_DIGEST_A,
                now_ms=self.now,
            )
            mark_dispatched(
                conn,
                task_id=t2,
                fence=leased.fence,
                effect_id=eff_id,
                now_ms=self.now,
            )
        finally:
            conn.close()

        c2 = self.client.delete(f"/v1/tasks/{t2}", headers=self.h1)
        self.assertEqual(c2.status_code, 409)

    def test_approvals_decide_once_and_reject_wrong_digest_reuse_and_expiry(self):
        created = self.client.post(
            "/v1/tasks",
            json=self._task_body("file.write", deadline_ms=5_000),
            headers={**self.h1, "Idempotency-Key": str(uuid4())},
        )
        self.assertEqual(created.status_code, 202)
        task_id = created.json()["id"]
        self.assertEqual(created.json()["state"], "waiting")

        conn = self._open_conn()
        try:
            approval_id, digest = conn.execute(
                "SELECT id, digest FROM approval WHERE task = ?",
                (task_id,),
            ).fetchone()
        finally:
            conn.close()

        # Cross-device -> 404.
        self.assertEqual(
            self.client.post(
                f"/v1/approvals/{approval_id}",
                json={"decision": "approve", "digest": digest, "assertion_ref": str(uuid4())},
                headers=self.h2,
            ).status_code,
            404,
        )
        # Wrong digest -> 409.
        self.assertEqual(
            self.client.post(
                f"/v1/approvals/{approval_id}",
                json={"decision": "approve", "digest": _DIGEST_B, "assertion_ref": str(uuid4())},
                headers=self.h1,
            ).status_code,
            409,
        )
        # Valid approve -> 204.
        assertion = str(uuid4())
        ok = self.client.post(
            f"/v1/approvals/{approval_id}",
            json={"decision": "approve", "digest": digest, "assertion_ref": assertion},
            headers=self.h1,
        )
        self.assertEqual(ok.status_code, 204)
        self.assertEqual(ok.content, b"")

        # Reused approval -> 409.
        reused = self.client.post(
            f"/v1/approvals/{approval_id}",
            json={"decision": "approve", "digest": digest, "assertion_ref": str(uuid4())},
            headers=self.h1,
        )
        self.assertEqual(reused.status_code, 409)

        # Second approval tested for expiry & assertion reuse.
        created2 = self.client.post(
            "/v1/tasks",
            json=self._task_body("file.write", deadline_ms=5_000),
            headers={**self.h1, "Idempotency-Key": str(uuid4())},
        )
        t2 = created2.json()["id"]
        conn = self._open_conn()
        try:
            a2, d2 = conn.execute(
                "SELECT id, digest FROM approval WHERE task = ?",
                (t2,),
            ).fetchone()
        finally:
            conn.close()

        # Reused assertion_ref -> 409.
        self.assertEqual(
            self.client.post(
                f"/v1/approvals/{a2}",
                json={"decision": "approve", "digest": d2, "assertion_ref": assertion},
                headers=self.h1,
            ).status_code,
            409,
        )
        # Expired -> 409.
        self.now = 99_000
        self.assertEqual(
            self.client.post(
                f"/v1/approvals/{a2}",
                json={"decision": "approve", "digest": d2, "assertion_ref": str(uuid4())},
                headers=self.h1,
            ).status_code,
            409,
        )

    def test_stop_freezes_admission_and_leasing(self):
        resp = self.client.post("/v1/stop", headers=self.h1)
        self.assertEqual(resp.status_code, 202)
        body = resp.json()
        self.assertTrue(body["stopped"])
        self.assertEqual(body["unacked_peers"], [])

        admit = self.client.post(
            "/v1/tasks",
            json=self._task_body("app.open"),
            headers={**self.h1, "Idempotency-Key": str(uuid4())},
        )
        self.assertEqual(admit.status_code, 503)

        conn = self._open_conn()
        try:
            self.assertIsNone(lease_next(conn, worker_id="w1", now_ms=self.now))
        finally:
            conn.close()

    def test_events_sse_schema_replay_gap_and_isolation(self):
        # Create one task for dev1 and one for dev2.
        r1 = self.client.post(
            "/v1/tasks",
            json=self._task_body("app.open"),
            headers={**self.h1, "Idempotency-Key": str(uuid4())},
        )
        r2 = self.client.post(
            "/v1/tasks",
            json=self._task_body("app.open"),
            headers={**self.h2, "Idempotency-Key": str(uuid4())},
        )
        t1, t2 = r1.json()["id"], r2.json()["id"]

        ev1 = self.client.get("/v1/events?after=0&max_events=10", headers=self.h1)
        self.assertEqual(ev1.status_code, 200)
        self.assertTrue(ev1.headers["content-type"].startswith("text/event-stream"))
        frames1 = _parse_sse(ev1.text)
        self.assertEqual(len(frames1), 1)
        name, eid, obj = frames1[0]
        self.assertEqual(name, "mikasa.event")
        self.assertEqual(eid, "1")
        self.assertEqual(set(obj.keys()), _EVENT_KEYS)
        self.assertEqual(obj["v"], 1)
        self.assertEqual(obj["task"], t1)
        self.assertEqual(obj["origin"], self.dev1)
        UUID(obj["id"])

        # Cross-device isolation: dev2 sees only its own event at cursor 2.
        ev2 = self.client.get("/v1/events", headers={**self.h2, "Last-Event-ID": "1"})
        frames2 = _parse_sse(ev2.text)
        self.assertEqual(len(frames2), 1)
        self.assertEqual(frames2[0][1], "2")
        self.assertEqual(frames2[0][2]["task"], t2)

        # Cursor ahead of latest emits snapshot_required.
        gap = self.client.get("/v1/events?after=99", headers=self.h1)
        gap_frames = _parse_sse(gap.text)
        self.assertEqual(len(gap_frames), 1)
        self.assertEqual(gap_frames[0][0], "mikasa.snapshot_required")
        self.assertEqual(gap_frames[0][2]["latest_cursor"], 2)

    def test_cli_init_stop_health_route_and_non_loopback_refusal(self):
        cli_db = Path(self.tmpdir.name) / "cli.db"
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli_main(["init-db", "--db", str(cli_db)]), 0)
        self.assertTrue(json.loads(buf.getvalue())["initialized"])

        # Non-loopback serve refused cleanly.
        self.assertNotEqual(cli_main(["serve", "--db", str(cli_db), "--host", "0.0.0.0"]), 0)

        # Offline stop works with no server running.
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(
                cli_main(["stop", "--db", str(cli_db), "--reason", "drill", "--actor", "owner"]),
                0,
            )
        self.assertTrue(json.loads(buf.getvalue())["stopped"])

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli_main(["health", "--db", str(cli_db)]), 0)
        self.assertTrue(json.loads(buf.getvalue())["stopped"])

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(
                cli_main(["route", "--text", "Set an alarm for tomorrow at 7 am."]),
                0,
            )
        routed = json.loads(buf.getvalue())
        self.assertEqual(routed["intent"], "alarm")
        self.assertEqual(routed["op"], "alarm.set")

    def test_unauthenticated_malformed_requests_return_403_on_all_5_endpoints(self):
        cases = (
            ("POST", "/v1/tasks", {"content": "{not-json", "headers": {"Idempotency-Key": "bad"}}),
            ("GET", "/v1/tasks/not-a-uuid", {}),
            ("DELETE", "/v1/tasks/not-a-uuid", {}),
            ("POST", "/v1/approvals/not-a-uuid", {"content": "{not-json"}),
            ("GET", "/v1/events?after=abc&max_events=nope", {"headers": {"Last-Event-ID": "bad"}}),
        )
        for method, path, kwargs in cases:
            with self.subTest(method=method, path=path):
                resp = self.client.request(method, path, **kwargs)
                self.assertEqual(resp.status_code, 403)

    def test_body_limit_chunked_and_malformed_or_duplicate_content_length(self):
        def chunk_gen():
            yield b"a" * 9_000
            yield b"b" * 9_000

        chunked = self.client.post(
            "/v1/tasks",
            content=chunk_gen(),
            headers={**self.h1, "Idempotency-Key": str(uuid4()), "Content-Type": "application/json"},
        )
        self.assertEqual(chunked.status_code, 413)

        async def _call_mw(headers: list[tuple[bytes, bytes]]) -> int:
            status_holder: list[int] = []

            async def dummy_app(_scope, _receive, _send):
                status_holder.append(200)

            async def receive():
                return {"type": "http.request", "body": b"{}", "more_body": False}

            async def send(msg):
                if msg["type"] == "http.response.start":
                    status_holder.append(msg["status"])

            mw = _BodyLimitMiddleware(dummy_app, max_body_bytes=16_384)
            await mw({"type": "http", "method": "POST", "headers": headers}, receive, send)
            return status_holder[0]

        for label, raw_headers in (
            ("negative", [(b"content-length", b"-5")]),
            ("plus", [(b"content-length", b"+10")]),
            ("underscore", [(b"content-length", b"1_000")]),
            ("whitespace", [(b"content-length", b" 5")]),
            ("non_digit", [(b"content-length", b"abc")]),
            ("duplicate", [(b"content-length", b"2"), (b"content-length", b"2")]),
        ):
            with self.subTest(label=label):
                self.assertEqual(asyncio.run(_call_mw(raw_headers)), 400)

        self.assertEqual(asyncio.run(_call_mw([(b"content-length", b"9" * 25)])), 413)

    def test_events_reject_unicode_and_huge_ints(self):
        # Test Latin-1 raw header octet 0xB2 ("²") directly against ASGI app since httpx blocks non-ASCII.
        async def _call_events_raw(last_id: bytes) -> int:
            statuses: list[int] = []

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(msg):
                if msg["type"] == "http.response.start":
                    statuses.append(msg["status"])

            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/v1/events",
                "raw_path": b"/v1/events",
                "query_string": b"",
                "headers": [
                    (b"x-mikasa-device-id", self.dev1.encode("ascii")),
                    (b"authorization", b"Bearer tok-dev1"),
                    (b"last-event-id", last_id),
                ],
                "server": ("testserver", 80),
            }
            await self.app(scope, receive, send)
            return statuses[0]

        self.assertEqual(asyncio.run(_call_events_raw(b"\xb2")), 422)

        for headers, path in (
            ({**self.h1, "Last-Event-ID": "9" * 25}, "/v1/events"),
            (self.h1, "/v1/events?after=%C2%B2"),
            (self.h1, f"/v1/events?after={'9' * 25}"),
            (self.h1, "/v1/events?max_events=%C2%B2"),
            (self.h1, f"/v1/events?max_events={'9' * 25}"),
            (self.h1, "/v1/events?max_events=0"),
            (self.h1, "/v1/events?max_events=1001"),
        ):
            with self.subTest(path=path, last_id=headers.get("Last-Event-ID")):
                self.assertEqual(self.client.get(path, headers=headers).status_code, 422)

    def test_idempotency_key_case_normalized(self):
        idem_lower = str(uuid4()).lower()
        body = self._task_body("app.open")
        r1 = self.client.post(
            "/v1/tasks", json=body, headers={**self.h1, "Idempotency-Key": idem_lower.upper()}
        )
        r2 = self.client.post(
            "/v1/tasks", json=body, headers={**self.h1, "Idempotency-Key": idem_lower}
        )
        self.assertEqual(r1.status_code, 202)
        self.assertEqual(r2.status_code, 202)
        self.assertEqual(r1.json()["id"], r2.json()["id"])

    def test_cli_missing_db_refusal_and_reconcile_end_to_end(self):
        missing = Path(self.tmpdir.name) / "does-not-exist.db"
        for argv in (
            ["serve", "--db", str(missing)],
            ["stop", "--db", str(missing), "--reason", "drill", "--actor", "owner"],
            ["health", "--db", str(missing)],
            [
                "reconcile",
                "--db",
                str(missing),
                "--task",
                str(uuid4()),
                "--effect",
                str(uuid4()),
                "--state",
                "failed",
            ],
        ):
            with self.subTest(cmd=argv[0]):
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = cli_main(argv)
                self.assertNotEqual(rc, 0)
                self.assertNotIn("Traceback", err.getvalue())
                self.assertFalse(missing.exists())

        # End-to-end reconcile via CLI.
        created = self.client.post(
            "/v1/tasks",
            json=self._task_body("app.open"),
            headers={**self.h1, "Idempotency-Key": str(uuid4())},
        )
        task_id = created.json()["id"]
        conn = self._open_conn()
        try:
            leased = lease_next(conn, worker_id="w1", now_ms=self.now)
            assert leased is not None and leased.task_id == task_id
            eff_id = prepare_effect(
                conn,
                task_id=task_id,
                fence=leased.fence,
                step=1,
                target_digest=_DIGEST_A,
                now_ms=self.now,
            )
            mark_dispatched(conn, task_id=task_id, fence=leased.fence, effect_id=eff_id, now_ms=self.now)
            record_outcome(
                conn,
                task_id=task_id,
                fence=leased.fence,
                effect_id=eff_id,
                outcome="unknown",
                now_ms=self.now,
            )
        finally:
            conn.close()

        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_main(
                [
                    "reconcile",
                    "--db",
                    str(self.db_path),
                    "--task",
                    task_id,
                    "--effect",
                    eff_id,
                    "--state",
                    "verified",
                    "--receipt",
                    _DIGEST_A,
                ]
            )
        self.assertEqual(rc, 0)
        res = json.loads(out.getvalue())
        self.assertEqual(res["state"], "verified")

        conn = self._open_conn()
        try:
            self.assertEqual(
                get_task(conn, task_id=task_id, device_id=self.dev1)["state"],
                "verified",
            )
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
