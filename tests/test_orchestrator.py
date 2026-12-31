"""Integration tests for brain.orchestrator end-to-end command pipeline."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from brain.inference import FakeModelProvider, InferenceError
from brain.memory import configure_memory_connection, register_source, write_memory
from brain.orchestrator import handle_command
from brain.scheduler import trigger_stop
from brain.storage import apply_migrations

ROOT = Path(__file__).resolve().parents[1]


class _FailingProvider:
    def generate(self, req):
        raise InferenceError("ollama offline")

    def stream(self, req):
        raise InferenceError("ollama offline")


class OrchestratorIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.db_path = Path(self.td.name) / "mikasa.sqlite3"
        self.conn = sqlite3.connect(str(self.db_path), isolation_level=None)
        self.addCleanup(self.conn.close)
        configure_memory_connection(self.conn)
        self.conn.executescript((ROOT / "reference" / "kit" / "contracts" / "schema.sql").read_text(encoding="utf-8"))
        apply_migrations(self.conn, ROOT / "migrations")
        register_source(self.conn, source_id="src-1", observed_ms=1000, allow_store=True, scope="private", purpose="memory")
        write_memory(
            self.conn,
            source_id="src-1",
            kind="semantic",
            subject_ref="user:1",
            predicate="tea",
            value="ginger chai",
            display_text="User prefers ginger chai",
            now_ms=1000,
            memory_id="m-chai",
            confidence="confirmed",
        )

    def test_blocked_approval_clarify_alarm_app_status_and_chat_paths(self):
        self.assertEqual(handle_command("Send 500 rupees via UPI", conn=self.conn).status, "blocked")
        self.assertEqual(handle_command("Delete my notes file", conn=self.conn).status, "needs_approval")
        self.assertEqual(handle_command("Remind me later", conn=self.conn).status, "needs_clarification")
        self.assertEqual(handle_command("કાલે સવારે સાત વાગ્યે એલાર્મ મૂકો", conn=self.conn).intent, "alarm")
        app_ok = handle_command("Open notepad", conn=self.conn)
        self.assertEqual(app_ok.status, "ok")
        self.assertIn("notepad", app_ok.data["resolved"].lower())
        self.assertEqual(handle_command("Check battery and ram", conn=self.conn).intent, "status")
        self.assertEqual(handle_command("नमस्ते", conn=self.conn).status, "ok")

    def test_memory_grounded_model_fallback_and_offline_degradation(self):
        fake = FakeModelProvider(
            responses={"What about chai?": '{"intent":"chat"}'},
            default_response="You prefer ginger chai.",
        )
        # First call returns JSON schema classification; second call returns answer.
        class _SeqProvider:
            def __init__(self):
                self.n = 0

            def generate(self, req):
                self.n += 1
                if self.n == 1:
                    return fake.generate(req)
                from brain.inference import ModelResponse
                return ModelResponse(text="You prefer ginger chai.", model=req.model, done=True, latency_ms=1.0)

            def stream(self, req):
                yield "ok"

        res = handle_command("What about chai?", conn=self.conn, provider=_SeqProvider(), now_ms=2000)
        self.assertEqual(res.status, "ok")
        self.assertTrue(res.used_model)
        self.assertGreaterEqual(res.memory_hits, 1)
        self.assertIn("ginger chai", res.message)

        # Offline provider fails honestly (never fabricates success).
        off = handle_command("Explain recursion briefly", conn=self.conn, provider=_FailingProvider(), now_ms=2000)
        self.assertEqual(off.status, "offline")
        self.assertFalse(off.used_model)

    def test_emergency_stop_blocks_commands_and_models(self):
        trigger_stop(self.conn, reason="test_stop", actor="owner", now_ms=3000)
        res = handle_command("Hello", conn=self.conn, provider=_FailingProvider(), now_ms=3001)
        self.assertEqual(res.status, "stopped")
        self.assertFalse(res.used_model)

    def test_qa_regressions_priority_scheduler_quarantine_fail_closed_and_memory_word(self):
        from brain.memory import mark_restored_quarantined
        from brain.priority_queue import Priority, PriorityInferenceScheduler
        from brain.orchestrator import _extract_memory_terms

        # 1. "Search my memory for chai" must NOT trigger system telemetry status!
        mem_q = handle_command("Search my memory for chai", conn=self.conn, now_ms=2000)
        self.assertNotEqual(mem_q.intent, "status")
        self.assertEqual(mem_q.memory_hits, 1)

        # 2. 2-char Gujarati word 'ચા' must be retained and danda stripped.
        self.assertIn("ચા", _extract_memory_terms("મારી ચા શું છે।"))

        # 3. PriorityInferenceScheduler kwarg bug fixed (uses timeout=).
        class _DummyProvider:
            def __init__(self):
                self.n = 0

            def generate(self, req):
                self.n += 1
                from brain.inference import ModelResponse
                return ModelResponse(
                    text='{"intent":"chat"}' if self.n == 1 else "ok-via-pq",
                    model=req.model,
                    done=True,
                    latency_ms=1.0,
                )

            def stream(self, req):
                yield "ok"

        pq = PriorityInferenceScheduler(_DummyProvider())
        self.addCleanup(pq.close)
        pq_res = handle_command(
            "Explain briefly",
            conn=self.conn,
            priority_scheduler=pq,
            priority=Priority.VOICE_INTERACTIVE,
            now_ms=2000,
        )
        self.assertEqual(pq_res.status, "ok")
        self.assertEqual(pq_res.message, "ok-via-pq")

        # 4. Quarantined DB fails closed for memory reads AND discloses quarantine warning.
        mark_restored_quarantined(self.conn)
        q_res = handle_command("What about chai?", conn=self.conn, provider=_DummyProvider(), now_ms=2000)
        self.assertEqual(q_res.memory_hits, 0)
        self.assertTrue(q_res.data["memory_quarantined"])
        self.assertIn("quarantined", q_res.message.lower())

        # 5. Unreadable control_state fails closed to stopped.
        empty_conn = sqlite3.connect(":memory:")
        self.addCleanup(empty_conn.close)
        bad_res = handle_command("Open calculator", conn=empty_conn, now_ms=2000)
        self.assertEqual(bad_res.status, "stopped")

        # 6. Oversized input rejected cleanly without crashing ModelRequest.
        big = handle_command("a" * 70_000, conn=self.conn, provider=_DummyProvider(), now_ms=2000)
        self.assertEqual(big.status, "blocked")


if __name__ == "__main__":
    unittest.main()
