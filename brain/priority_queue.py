"""Bounded, deterministic, thread-safe priority scheduler for one inference runner."""

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum
import math
import threading
import time
from typing import Any
from uuid import uuid4

from brain.inference import ModelProvider, ModelRequest, ModelResponse


class Priority(IntEnum):
    """Inference priority bands; lower integer runs first."""

    VOICE_INTERACTIVE = 0
    USER_INTERACTIVE = 1
    NORMAL = 2
    BACKGROUND_LEARNING = 3


class PriorityQueueError(Exception):
    """Base error for priority inference scheduling."""


class QueueFullError(PriorityQueueError):
    """Raised when queued waiters reach max_queue_depth."""


class SchedulerStoppedError(PriorityQueueError):
    """Raised when submitting to a stopped or closed scheduler."""


class JobCancelledError(PriorityQueueError):
    """Raised when waiting on a job cancelled before execution."""


@dataclass(slots=True)
class QueuedInferenceJob:
    """Handle for a submitted inference request."""

    job_id: str
    req: ModelRequest = field(repr=False)
    priority: Priority
    enqueued_at: float
    seq: int
    state: str = "queued"
    _done: threading.Event = field(default_factory=threading.Event, init=False, repr=False)
    _result: ModelResponse | None = field(default=None, init=False, repr=False)
    _error: BaseException | None = field(default=None, init=False, repr=False)

    def result(self, timeout: float | None = None) -> ModelResponse:
        """Block until the job completes, fails, or is cancelled."""
        if not self._done.wait(timeout=timeout):
            raise TimeoutError(f"inference job {self.job_id} timed out")
        if self._error is not None:
            raise self._error
        assert self._result is not None
        return self._result


def _effective_priority(
    priority: Priority,
    enqueued_at: float,
    now: float,
    aging_seconds: float,
) -> int:
    if priority == Priority.VOICE_INTERACTIVE:
        return int(priority)
    waited = max(0.0, now - enqueued_at)
    if waited < aging_seconds:
        return int(priority)
    bumps = int(waited // aging_seconds)
    # Anti-starvation never promotes past USER_INTERACTIVE; VOICE_INTERACTIVE stays highest.
    return max(int(Priority.USER_INTERACTIVE), int(priority) - bumps)


class PriorityInferenceScheduler:
    """Single-runner priority queue enforcing exclusive provider.generate() access."""

    def __init__(
        self,
        provider: ModelProvider,
        *,
        max_queue_depth: int = 16,
        aging_seconds: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not callable(getattr(provider, "generate", None)):
            raise TypeError("provider must expose a callable generate method")
        if type(max_queue_depth) is not int or max_queue_depth < 1:
            raise ValueError("max_queue_depth must be a strict int >= 1")
        if (
            type(aging_seconds) not in (int, float)
            or isinstance(aging_seconds, bool)
            or not math.isfinite(aging_seconds)
            or float(aging_seconds) <= 0.0
        ):
            raise ValueError("aging_seconds must be a finite number > 0")
        if not callable(clock):
            raise TypeError("clock must be callable")

        self._provider = provider
        self._max_queue_depth = max_queue_depth
        self._aging_seconds = float(aging_seconds)
        self._clock = clock

        self._cond = threading.Condition(threading.Lock())
        self._queue: list[QueuedInferenceJob] = []
        self._worker: threading.Thread | None = None
        self._running = False
        self._stopped = False
        self._closed = False
        self._next_seq = 0

        self._submitted = 0
        self._completed = 0
        self._cancelled = 0
        self._rejected = 0
        self._wait_ms_by_priority: dict[Priority, float] = {p: 0.0 for p in Priority}

    def submit(
        self,
        req: ModelRequest,
        priority: Priority = Priority.NORMAL,
    ) -> QueuedInferenceJob:
        """Enqueue a ModelRequest and return its handle, or reject on stop/backpressure."""
        if type(req) is not ModelRequest:
            raise TypeError("req must be a ModelRequest")
        if not isinstance(priority, Priority):
            raise TypeError("priority must be a Priority")

        with self._cond:
            if self._stopped or self._closed:
                self._rejected += 1
                raise SchedulerStoppedError("inference scheduler is stopped")
            if len(self._queue) >= self._max_queue_depth:
                self._rejected += 1
                raise QueueFullError("inference queue is full")

            now = float(self._clock())
            seq = self._next_seq
            self._next_seq += 1
            job = QueuedInferenceJob(
                job_id=uuid4().hex,
                req=req,
                priority=priority,
                enqueued_at=now,
                seq=seq,
            )
            self._queue.append(job)
            self._submitted += 1
            self._ensure_worker_locked()
            self._cond.notify_all()
            return job

    def run(
        self,
        req: ModelRequest,
        priority: Priority = Priority.NORMAL,
        *,
        timeout: float | None = None,
    ) -> ModelResponse:
        """Submit a request and block for its result, cancelling if still queued on timeout."""
        job = self.submit(req, priority=priority)
        try:
            return job.result(timeout=timeout)
        except TimeoutError:
            self.cancel(job.job_id)
            raise

    def cancel(self, job_id: str) -> bool:
        """Cancel a queued job before execution starts. Returns True if cancelled."""
        if type(job_id) is not str or not job_id:
            return False
        with self._cond:
            for idx, job in enumerate(self._queue):
                if job.job_id == job_id:
                    del self._queue[idx]
                    self._mark_cancelled_locked(job, "job cancelled before execution")
                    self._cond.notify_all()
                    return True
            return False

    def emergency_stop(self) -> int:
        """Reject new submissions and cancel all unstarted queued jobs without killing in-flight."""
        with self._cond:
            self._stopped = True
            cancelled = len(self._queue)
            for job in self._queue:
                self._mark_cancelled_locked(job, "scheduler emergency-stopped")
            self._queue.clear()
            self._cond.notify_all()
            return cancelled

    def resume(self) -> None:
        """Re-enable submissions after emergency_stop()."""
        with self._cond:
            if self._closed:
                raise SchedulerStoppedError("inference scheduler is closed")
            self._stopped = False
            self._cond.notify_all()

    def close(self, timeout: float = 5.0) -> None:
        """Stop accepting work, cancel queued jobs, and join the worker thread."""
        with self._cond:
            self._closed = True
            self._stopped = True
            for job in self._queue:
                self._mark_cancelled_locked(job, "scheduler closed")
            self._queue.clear()
            worker = self._worker
            self._cond.notify_all()
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=timeout)

    def stats(self) -> dict[str, Any]:
        """Return redacted aggregate counters and wait totals with zero prompt text."""
        with self._cond:
            return {
                "submitted": self._submitted,
                "completed": self._completed,
                "cancelled": self._cancelled,
                "rejected": self._rejected,
                "in_flight": 1 if self._running else 0,
                "queued": len(self._queue),
                "stopped": self._stopped,
                "wait_ms_by_priority": {
                    p.name: round(self._wait_ms_by_priority[p], 3)
                    for p in Priority
                },
            }

    def _mark_cancelled_locked(self, job: QueuedInferenceJob, reason: str) -> None:
        job.state = "cancelled"
        job._error = JobCancelledError(reason)
        job._done.set()
        self._cancelled += 1

    def _ensure_worker_locked(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(
                target=self._worker_loop,
                name="mikasa-priority-inference",
                daemon=True,
            )
            self._worker.start()

    def _pop_next_locked(self, now: float) -> QueuedInferenceJob:
        best_idx = 0
        best = self._queue[0]
        best_key = (
            _effective_priority(best.priority, best.enqueued_at, now, self._aging_seconds),
            best.seq,
        )
        for idx in range(1, len(self._queue)):
            cand = self._queue[idx]
            cand_key = (
                _effective_priority(cand.priority, cand.enqueued_at, now, self._aging_seconds),
                cand.seq,
            )
            if cand_key < best_key:
                best_idx = idx
                best = cand
                best_key = cand_key
        del self._queue[best_idx]
        return best

    def _worker_loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._closed:
                    self._cond.wait()
                if not self._queue and self._closed:
                    return
                now = float(self._clock())
                job = self._pop_next_locked(now)
                job.state = "running"
                self._running = True
                wait_ms = max(0.0, (now - job.enqueued_at) * 1000.0)
                self._wait_ms_by_priority[job.priority] += wait_ms

            result: ModelResponse | None = None
            error: BaseException | None = None
            try:
                result = self._provider.generate(job.req)
            except BaseException as exc:
                error = exc
            finally:
                with self._cond:
                    self._running = False
                    if error is not None:
                        job._error = error
                        job.state = "failed"
                    else:
                        job._result = result
                        job.state = "completed"
                        self._completed += 1
                    job._done.set()
                    self._cond.notify_all()
            if error is not None and not isinstance(error, Exception):
                raise error
