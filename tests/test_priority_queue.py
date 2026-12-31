"""Unit tests for the single-runner priority inference scheduler."""

from collections.abc import Iterator
import json
import threading
import time
import unittest

from brain.inference import InferenceError, ModelRequest, ModelResponse
from brain.priority_queue import (
    JobCancelledError,
    Priority,
    PriorityInferenceScheduler,
    QueueFullError,
    SchedulerStoppedError,
)


def _req(prompt: str) -> ModelRequest:
    return ModelRequest(model="qwen-test", prompt=prompt)


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._lock = threading.Lock()
        self._now = start

    def __call__(self) -> float:
        with self._lock:
            return self._now

    def advance(self, seconds: float) -> float:
        with self._lock:
            self._now += seconds
            return self._now


class ControlledProvider:
    """In-memory provider with optional per-prompt entry/release gates and concurrency tracking."""

    def __init__(
        self,
        *,
        gate_prompts: set[str] | None = None,
        delay_s: float = 0.0,
        fail_prompts: dict[str, Exception] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._gate_prompts = set(gate_prompts or ())
        self._delay_s = delay_s
        self._fail_prompts = dict(fail_prompts or {})

        self.order: list[str] = []
        self.active = 0
        self.max_active = 0
        self.entered: dict[str, threading.Event] = {
            p: threading.Event() for p in self._gate_prompts
        }
        self.release: dict[str, threading.Event] = {
            p: threading.Event() for p in self._gate_prompts
        }

    def generate(self, req: ModelRequest) -> ModelResponse:
        with self._lock:
            self.active += 1
            if self.active > self.max_active:
                self.max_active = self.active
            self.order.append(req.prompt)
        try:
            if req.prompt in self._gate_prompts:
                self.entered[req.prompt].set()
                self.release[req.prompt].wait(timeout=5.0)
            if self._delay_s > 0.0:
                time.sleep(self._delay_s)
            if req.prompt in self._fail_prompts:
                raise self._fail_prompts[req.prompt]
            return ModelResponse(text=f"ok:{req.prompt}", model=req.model, done=True, latency_ms=0.0)
        finally:
            with self._lock:
                self.active -= 1

    def stream(self, req: ModelRequest) -> Iterator[str]:
        yield self.generate(req).text


class PriorityInferenceSchedulerTests(unittest.TestCase):
    def test_voice_jumps_ahead_of_queued_normal_and_background(self) -> None:
        provider = ControlledProvider(gate_prompts={"bg-inflight"})
        sched = PriorityInferenceScheduler(provider, max_queue_depth=8, aging_seconds=10.0)
        try:
            bg_in_flight = sched.submit(_req("bg-inflight"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["bg-inflight"].wait(timeout=2.0))

            n1 = sched.submit(_req("normal-1"), Priority.NORMAL)
            bg2 = sched.submit(_req("bg-2"), Priority.BACKGROUND_LEARNING)
            v1 = sched.submit(_req("voice-1"), Priority.VOICE_INTERACTIVE)

            mid = sched.stats()
            self.assertEqual(mid["in_flight"], 1)
            self.assertEqual(mid["queued"], 3)

            provider.release["bg-inflight"].set()
            self.assertEqual(v1.result(timeout=2.0).text, "ok:voice-1")
            self.assertEqual(n1.result(timeout=2.0).text, "ok:normal-1")
            self.assertEqual(bg2.result(timeout=2.0).text, "ok:bg-2")
            self.assertEqual(bg_in_flight.result(timeout=2.0).text, "ok:bg-inflight")

            self.assertEqual(provider.order, ["bg-inflight", "voice-1", "normal-1", "bg-2"])
            self.assertEqual(provider.max_active, 1)
        finally:
            sched.close()

    def test_fifo_preserved_within_equal_priority(self) -> None:
        provider = ControlledProvider(gate_prompts={"blocker"})
        sched = PriorityInferenceScheduler(provider, max_queue_depth=16, aging_seconds=10.0)
        try:
            blocker = sched.submit(_req("blocker"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["blocker"].wait(timeout=2.0))

            jobs = [
                sched.submit(_req("n1"), Priority.NORMAL),
                sched.submit(_req("n2"), Priority.NORMAL),
                sched.submit(_req("v1"), Priority.VOICE_INTERACTIVE),
                sched.submit(_req("n3"), Priority.NORMAL),
                sched.submit(_req("v2"), Priority.VOICE_INTERACTIVE),
                sched.submit(_req("bg1"), Priority.BACKGROUND_LEARNING),
                sched.submit(_req("bg2"), Priority.BACKGROUND_LEARNING),
            ]
            provider.release["blocker"].set()
            blocker.result(timeout=2.0)
            for job in jobs:
                job.result(timeout=2.0)

            self.assertEqual(
                provider.order,
                ["blocker", "v1", "v2", "n1", "n2", "n3", "bg1", "bg2"],
            )
        finally:
            sched.close()

    def test_aging_prevents_normal_starvation_and_never_beats_voice(self) -> None:
        clock = FakeClock(start=100.0)
        provider = ControlledProvider(gate_prompts={"blocker"})
        sched = PriorityInferenceScheduler(
            provider, max_queue_depth=16, aging_seconds=10.0, clock=clock
        )
        try:
            blocker = sched.submit(_req("blocker"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["blocker"].wait(timeout=2.0))

            # Submitted at t=100.0: waits 10.0s before release -> ages from NORMAL(2) to USER_INTERACTIVE(1).
            normal_old = sched.submit(_req("normal-old"), Priority.NORMAL)
            # Submitted at t=100.0: waits 10.0s -> ages from BACKGROUND_LEARNING(3) to NORMAL(2).
            bg_old = sched.submit(_req("bg-old"), Priority.BACKGROUND_LEARNING)

            clock.advance(5.0)  # t=105.0
            # Submitted at t=105.0: waits 5.0s -> stays NORMAL(2).
            normal_fresh = sched.submit(_req("normal-fresh"), Priority.NORMAL)

            clock.advance(5.0)  # t=110.0
            # Newer USER_INTERACTIVE arrives after normal-old aged to effective USER_INTERACTIVE.
            user_new = sched.submit(_req("user-new"), Priority.USER_INTERACTIVE)
            # VOICE_INTERACTIVE still outranks everything, including aged jobs.
            voice_new = sched.submit(_req("voice-new"), Priority.VOICE_INTERACTIVE)

            provider.release["blocker"].set()
            for job in (blocker, normal_old, bg_old, normal_fresh, user_new, voice_new):
                job.result(timeout=2.0)

            self.assertEqual(
                provider.order,
                ["blocker", "voice-new", "normal-old", "user-new", "bg-old", "normal-fresh"],
            )
            stats = sched.stats()
            self.assertGreaterEqual(stats["wait_ms_by_priority"]["NORMAL"], 10000.0)
            self.assertGreaterEqual(stats["wait_ms_by_priority"]["BACKGROUND_LEARNING"], 10000.0)
        finally:
            sched.close()

    def test_aging_cap_keeps_voice_highest_even_after_long_wait(self) -> None:
        clock = FakeClock(start=0.0)
        provider = ControlledProvider(gate_prompts={"blocker"})
        sched = PriorityInferenceScheduler(
            provider, max_queue_depth=8, aging_seconds=10.0, clock=clock
        )
        try:
            blocker = sched.submit(_req("blocker"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["blocker"].wait(timeout=2.0))

            bg_ancient = sched.submit(_req("bg-ancient"), Priority.BACKGROUND_LEARNING)
            clock.advance(100.0)  # 10x aging_seconds; cap is USER_INTERACTIVE(1), never 0.
            voice_now = sched.submit(_req("voice-now"), Priority.VOICE_INTERACTIVE)
            user_now = sched.submit(_req("user-now"), Priority.USER_INTERACTIVE)

            provider.release["blocker"].set()
            for job in (blocker, bg_ancient, voice_now, user_now):
                job.result(timeout=2.0)

            self.assertEqual(provider.order, ["blocker", "voice-now", "bg-ancient", "user-now"])
        finally:
            sched.close()

    def test_unaged_normal_does_not_beat_user_interactive(self) -> None:
        clock = FakeClock(start=0.0)
        provider = ControlledProvider(gate_prompts={"blocker"})
        sched = PriorityInferenceScheduler(
            provider, max_queue_depth=8, aging_seconds=10.0, clock=clock
        )
        try:
            blocker = sched.submit(_req("blocker"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["blocker"].wait(timeout=2.0))

            normal_wait = sched.submit(_req("normal-wait"), Priority.NORMAL)
            clock.advance(9.9)
            user_new = sched.submit(_req("user-new"), Priority.USER_INTERACTIVE)

            provider.release["blocker"].set()
            for job in (blocker, normal_wait, user_new):
                job.result(timeout=2.0)

            self.assertEqual(provider.order, ["blocker", "user-new", "normal-wait"])
        finally:
            sched.close()

    def test_cancel_before_execution_and_unknown_or_inflight(self) -> None:
        provider = ControlledProvider(gate_prompts={"blocker"})
        sched = PriorityInferenceScheduler(provider, max_queue_depth=8)
        try:
            blocker = sched.submit(_req("blocker"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["blocker"].wait(timeout=2.0))

            j_cancel = sched.submit(_req("drop-me"), Priority.NORMAL)
            j_keep = sched.submit(_req("keep-me"), Priority.NORMAL)

            self.assertTrue(sched.cancel(j_cancel.job_id))
            self.assertFalse(sched.cancel(j_cancel.job_id))
            self.assertFalse(sched.cancel(blocker.job_id))
            self.assertFalse(sched.cancel("missing-id"))
            self.assertFalse(sched.cancel(""))

            with self.assertRaises(JobCancelledError):
                j_cancel.result(timeout=1.0)

            provider.release["blocker"].set()
            self.assertEqual(blocker.result(timeout=2.0).text, "ok:blocker")
            self.assertEqual(j_keep.result(timeout=2.0).text, "ok:keep-me")
            self.assertEqual(provider.order, ["blocker", "keep-me"])

            stats = sched.stats()
            self.assertEqual(stats["submitted"], 3)
            self.assertEqual(stats["completed"], 2)
            self.assertEqual(stats["cancelled"], 1)
            self.assertEqual(stats["queued"], 0)
            self.assertEqual(stats["in_flight"], 0)
        finally:
            sched.close()

    def test_queue_full_backpressure(self) -> None:
        provider = ControlledProvider(gate_prompts={"blocker"})
        sched = PriorityInferenceScheduler(provider, max_queue_depth=2)
        try:
            blocker = sched.submit(_req("blocker"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["blocker"].wait(timeout=2.0))

            j1 = sched.submit(_req("q1"), Priority.NORMAL)
            j2 = sched.submit(_req("q2"), Priority.NORMAL)

            with self.assertRaises(QueueFullError):
                sched.submit(_req("overflow"), Priority.VOICE_INTERACTIVE)

            stats = sched.stats()
            self.assertEqual(stats["queued"], 2)
            self.assertEqual(stats["in_flight"], 1)
            self.assertEqual(stats["rejected"], 1)

            provider.release["blocker"].set()
            for job in (blocker, j1, j2):
                job.result(timeout=2.0)

            j4 = sched.submit(_req("after-drain"), Priority.NORMAL)
            self.assertEqual(j4.result(timeout=2.0).text, "ok:after-drain")
        finally:
            sched.close()

    def test_emergency_stop_rejects_cancels_queued_allows_inflight_and_resumes(self) -> None:
        provider = ControlledProvider(gate_prompts={"blocker"})
        sched = PriorityInferenceScheduler(provider, max_queue_depth=8)
        try:
            blocker = sched.submit(_req("blocker"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["blocker"].wait(timeout=2.0))

            q1 = sched.submit(_req("q1"), Priority.VOICE_INTERACTIVE)
            q2 = sched.submit(_req("q2"), Priority.NORMAL)

            cancelled_count = sched.emergency_stop()
            self.assertEqual(cancelled_count, 2)

            stopped_stats = sched.stats()
            self.assertTrue(stopped_stats["stopped"])
            self.assertEqual(stopped_stats["queued"], 0)
            self.assertEqual(stopped_stats["in_flight"], 1)
            self.assertEqual(stopped_stats["cancelled"], 2)

            with self.assertRaises(SchedulerStoppedError):
                sched.submit(_req("blocked-while-stopped"), Priority.VOICE_INTERACTIVE)
            self.assertEqual(sched.stats()["rejected"], 1)

            with self.assertRaises(JobCancelledError):
                q1.result(timeout=1.0)
            with self.assertRaises(JobCancelledError):
                q2.result(timeout=1.0)

            # In-flight job completes cleanly without abrupt interruption.
            provider.release["blocker"].set()
            self.assertEqual(blocker.result(timeout=2.0).text, "ok:blocker")

            # Still stopped until explicit resume().
            with self.assertRaises(SchedulerStoppedError):
                sched.submit(_req("still-stopped"), Priority.NORMAL)
            self.assertEqual(sched.stats()["rejected"], 2)

            sched.resume()
            self.assertFalse(sched.stats()["stopped"])
            resumed = sched.submit(_req("after-resume"), Priority.NORMAL)
            self.assertEqual(resumed.result(timeout=2.0).text, "ok:after-resume")
            self.assertEqual(provider.order, ["blocker", "after-resume"])
        finally:
            sched.close()

    def test_zero_concurrent_calls_under_heavy_threaded_contention(self) -> None:
        provider = ControlledProvider(delay_s=0.005)
        sched = PriorityInferenceScheduler(provider, max_queue_depth=32)
        barrier = threading.Barrier(16)
        results: list[str] = []
        errors: list[BaseException] = []
        res_lock = threading.Lock()

        def worker(idx: int) -> None:
            prio = Priority(idx % 4)
            prompt = f"job-{idx}"
            try:
                barrier.wait(timeout=2.0)
                resp = sched.run(_req(prompt), priority=prio, timeout=5.0)
                with res_lock:
                    results.append(resp.text)
            except BaseException as exc:
                with res_lock:
                    errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
        try:
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10.0)

            self.assertEqual(errors, [])
            self.assertEqual(len(results), 16)
            self.assertEqual(provider.max_active, 1)
            self.assertEqual(sched.stats()["completed"], 16)
        finally:
            sched.close()

    def test_stats_redacted_and_provider_error_does_not_kill_worker(self) -> None:
        secret = "SENTINEL_SECRET_PROMPT_XYZ_987"
        provider = ControlledProvider(fail_prompts={secret: InferenceError("boom")})
        sched = PriorityInferenceScheduler(provider, max_queue_depth=4)
        try:
            bad = sched.submit(_req(secret), Priority.NORMAL)
            self.assertNotIn(secret, repr(bad))
            with self.assertRaises(InferenceError):
                bad.result(timeout=2.0)

            good = sched.submit(_req("after-error"), Priority.NORMAL)
            self.assertEqual(good.result(timeout=2.0).text, "ok:after-error")

            stats = sched.stats()
            self.assertEqual(
                set(stats.keys()),
                {
                    "submitted",
                    "completed",
                    "cancelled",
                    "rejected",
                    "in_flight",
                    "queued",
                    "stopped",
                    "wait_ms_by_priority",
                },
            )
            self.assertEqual(stats["submitted"], 2)
            self.assertEqual(stats["completed"], 1)
            self.assertNotIn(secret, json.dumps(stats))
        finally:
            sched.close()

    def test_run_timeout_cancels_queued_job(self) -> None:
        provider = ControlledProvider(gate_prompts={"blocker"})
        sched = PriorityInferenceScheduler(provider, max_queue_depth=4)
        try:
            blocker = sched.submit(_req("blocker"), Priority.BACKGROUND_LEARNING)
            self.assertTrue(provider.entered["blocker"].wait(timeout=2.0))

            with self.assertRaises(TimeoutError):
                sched.run(_req("will-timeout"), Priority.NORMAL, timeout=0.05)

            self.assertEqual(sched.stats()["cancelled"], 1)
            provider.release["blocker"].set()
            blocker.result(timeout=2.0)
            self.assertEqual(provider.order, ["blocker"])
        finally:
            sched.close()

    def test_validation_errors(self) -> None:
        provider = ControlledProvider()
        with self.assertRaises(TypeError):
            PriorityInferenceScheduler(object())  # type: ignore[arg-type]
        for bad_depth in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                PriorityInferenceScheduler(provider, max_queue_depth=bad_depth)  # type: ignore[arg-type]
        for bad_aging in (0, -1.0, float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                PriorityInferenceScheduler(provider, aging_seconds=bad_aging)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            PriorityInferenceScheduler(provider, clock="not-callable")  # type: ignore[arg-type]

        sched = PriorityInferenceScheduler(provider)
        try:
            with self.assertRaises(TypeError):
                sched.submit("not-a-request")  # type: ignore[arg-type]
            with self.assertRaises(TypeError):
                sched.submit(_req("ok"), priority=0)  # type: ignore[arg-type]
        finally:
            sched.close()


if __name__ == "__main__":
    unittest.main()
