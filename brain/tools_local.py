"""Deterministic local P1/P2 helper tools (F24, F28, F31, F32, F33, F34).

Pure stdlib, zero network, zero banking screen capture, zero financial
transactions, and zero automatic workflow activation.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
import csv
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal, InvalidOperation
import io
import math
from types import MappingProxyType
from zoneinfo import ZoneInfo

from brain.policy import ActionClass, Decision, PolicyContext, evaluate_plan
from brain.registry import resolve_op_action

DEFAULT_TIMEZONE = "Asia/Kolkata"
MAX_ANALYSIS_ROWS = 100_000


def _require_non_empty_str(value: object, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _require_int(value: object, field: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{field} must be an int >= {minimum}")
    return value


def _to_decimal(value: object, field: str) -> Decimal:
    if type(value) is bool:
        raise ValueError(f"{field} must not be a bool")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{field} must be finite")
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field} is not a valid decimal number") from exc
    if not dec.is_finite():
        raise ValueError(f"{field} must be finite")
    return dec


# ---------------------------------------------------------------------------
# F28 · Deterministic data analysis with row-count reconciliation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnalysisResult:
    input_rows: int
    valid_rows: int
    skipped_rows: int
    reconciled: bool
    total: Decimal
    mean: Decimal | None
    minimum: Decimal | None
    maximum: Decimal | None
    by_group: Mapping[str, Decimal]


def analyze_csv_column(
    csv_text: str,
    value_column: str,
    *,
    group_column: str | None = None,
) -> AnalysisResult:
    """Compute exact Decimal totals and group sums with row-count reconciliation."""
    if type(csv_text) is not str:
        raise TypeError("csv_text must be a str")
    value_col = _require_non_empty_str(value_column, "value_column")
    group_col = _require_non_empty_str(group_column, "group_column") if group_column is not None else None

    reader = csv.DictReader(io.StringIO(csv_text))
    if reader.fieldnames is None or value_col not in reader.fieldnames:
        raise ValueError(f"missing column: {value_col}")
    if group_col is not None and group_col not in reader.fieldnames:
        raise ValueError(f"missing column: {group_col}")

    input_rows = 0
    valid_rows = 0
    skipped_rows = 0
    total = Decimal("0")
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    groups: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))

    for row in reader:
        input_rows += 1
        if input_rows > MAX_ANALYSIS_ROWS:
            raise ValueError(f"input exceeds MAX_ANALYSIS_ROWS ({MAX_ANALYSIS_ROWS})")
        raw_val = row.get(value_col)
        if raw_val is None or not raw_val.strip():
            skipped_rows += 1
            continue
        amount = _to_decimal(raw_val, f"{value_col}[row {input_rows}]")
        valid_rows += 1
        total += amount
        minimum = amount if minimum is None or amount < minimum else minimum
        maximum = amount if maximum is None or amount > maximum else maximum
        if group_col is not None:
            key = (row.get(group_col) or "").strip() or "(empty)"
            groups[key] += amount

    mean = (total / valid_rows) if valid_rows > 0 else None
    return AnalysisResult(
        input_rows=input_rows,
        valid_rows=valid_rows,
        skipped_rows=skipped_rows,
        reconciled=(input_rows == valid_rows + skipped_rows),
        total=total,
        mean=mean,
        minimum=minimum,
        maximum=maximum,
        by_group=MappingProxyType(dict(sorted(groups.items()))),
    )


# ---------------------------------------------------------------------------
# F31 · Local-only finance entry summarizer (no transactions / no capture)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FinanceEntry:
    entry_id: str
    category: str
    amount_paise: int
    kind: str  # "income" or "expense"
    note: str = ""

    def __post_init__(self) -> None:
        _require_non_empty_str(self.entry_id, "entry_id")
        _require_non_empty_str(self.category, "category")
        _require_int(self.amount_paise, "amount_paise", minimum=0)
        if self.kind not in ("income", "expense"):
            raise ValueError("kind must be 'income' or 'expense'")
        if type(self.note) is not str:
            raise ValueError("note must be a str")


@dataclass(frozen=True, slots=True)
class FinanceSummary:
    entry_count: int
    income_paise: int
    expense_paise: int
    net_paise: int
    expense_by_category_paise: Mapping[str, int]
    reconciled: bool


def summarize_finance_entries(entries: Sequence[FinanceEntry]) -> FinanceSummary:
    """Summarize locally supplied structured entries without banking access."""
    if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)):
        raise TypeError("entries must be a sequence of FinanceEntry")
    income = 0
    expense = 0
    seen_ids: set[str] = set()
    by_cat: dict[str, int] = defaultdict(int)
    for entry in entries:
        if type(entry) is not FinanceEntry:
            raise TypeError("every item must be a FinanceEntry")
        if entry.entry_id in seen_ids:
            raise ValueError(f"duplicate entry_id: {entry.entry_id}")
        seen_ids.add(entry.entry_id)
        if entry.kind == "income":
            income += entry.amount_paise
        else:
            expense += entry.amount_paise
            by_cat[entry.category] += entry.amount_paise
    return FinanceSummary(
        entry_count=len(entries),
        income_paise=income,
        expense_paise=expense,
        net_paise=income - expense,
        expense_by_category_paise=MappingProxyType(dict(sorted(by_cat.items()))),
        reconciled=(sum(by_cat.values()) == expense),
    )


# ---------------------------------------------------------------------------
# F32 · Day planning with exact interval overlap detection
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScheduleBlock:
    block_id: str
    title: str
    start_ms: int
    end_ms: int

    def __post_init__(self) -> None:
        _require_non_empty_str(self.block_id, "block_id")
        _require_non_empty_str(self.title, "title")
        _require_int(self.start_ms, "start_ms", minimum=0)
        _require_int(self.end_ms, "end_ms", minimum=1)
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be greater than start_ms")


@dataclass(frozen=True, slots=True)
class DayPlan:
    ordered_blocks: tuple[ScheduleBlock, ...]
    overlaps: tuple[tuple[str, str], ...]
    has_conflicts: bool


def plan_day_schedule(blocks: Sequence[ScheduleBlock]) -> DayPlan:
    """Sort blocks chronologically and report every overlapping pair."""
    if not isinstance(blocks, Sequence) or isinstance(blocks, (str, bytes)):
        raise TypeError("blocks must be a sequence of ScheduleBlock")
    for block in blocks:
        if type(block) is not ScheduleBlock:
            raise TypeError("every item must be a ScheduleBlock")
    ordered = tuple(sorted(blocks, key=lambda b: (b.start_ms, b.end_ms, b.block_id)))
    overlaps: list[tuple[str, str]] = []
    for idx, left in enumerate(ordered):
        for right in ordered[idx + 1 :]:
            if right.start_ms < left.end_ms:
                overlaps.append((left.block_id, right.block_id))
            else:
                break
    return DayPlan(
        ordered_blocks=ordered,
        overlaps=tuple(overlaps),
        has_conflicts=bool(overlaps),
    )


# ---------------------------------------------------------------------------
# F33 · Education study quiz grader and progress tracker
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class QuizQuestion:
    question_id: str
    prompt: str
    correct_answer: str


@dataclass(frozen=True, slots=True)
class QuizResult:
    topic: str
    correct: int
    total: int
    score: float
    missed_ids: tuple[str, ...]


def grade_quiz(
    topic: str,
    questions: Sequence[QuizQuestion],
    answers: Mapping[str, str],
) -> QuizResult:
    """Grade quiz answers deterministically (case/whitespace normalized)."""
    clean_topic = _require_non_empty_str(topic, "topic")
    if not questions:
        raise ValueError("questions must be non-empty")
    correct = 0
    missed: list[str] = []
    for q in questions:
        if type(q) is not QuizQuestion:
            raise TypeError("every question must be a QuizQuestion")
        expected = q.correct_answer.strip().casefold()
        raw_ans = answers.get(q.question_id, "")
        given = raw_ans.strip().casefold() if type(raw_ans) is str else ""
        if expected and given == expected:
            correct += 1
        else:
            missed.append(q.question_id)
    total = len(questions)
    return QuizResult(
        topic=clean_topic,
        correct=correct,
        total=total,
        score=correct / total,
        missed_ids=tuple(missed),
    )


# ---------------------------------------------------------------------------
# F34 · Versioned workflow draft extraction with policy check & preview gate
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WorkflowStepDraft:
    step_id: str
    op: str
    target_hint: str | None = None


@dataclass(frozen=True, slots=True)
class WorkflowDraft:
    workflow_id: str
    version: int
    steps: tuple[WorkflowStepDraft, ...]
    policy_decision: Decision
    active: bool
    requires_preview_confirmation: bool


def extract_workflow_draft(
    workflow_id: str,
    version: int,
    steps: Sequence[WorkflowStepDraft],
    context: PolicyContext,
) -> WorkflowDraft:
    """Build an inactive versioned workflow draft validated against policy."""
    wf_id = _require_non_empty_str(workflow_id, "workflow_id")
    wf_ver = _require_int(version, "version", minimum=1)
    if not steps or len(steps) > 8:
        raise ValueError("workflow must contain between 1 and 8 steps")
    policy_steps: list[tuple[ActionClass | str, str | None]] = []
    seen: set[str] = set()
    for step in steps:
        if type(step) is not WorkflowStepDraft:
            raise TypeError("every step must be a WorkflowStepDraft")
        _require_non_empty_str(step.step_id, "step_id")
        if step.step_id in seen:
            raise ValueError(f"duplicate step_id: {step.step_id}")
        seen.add(step.step_id)
        resolved = resolve_op_action(step.op)
        policy_steps.append((resolved if resolved is not None else step.op, step.target_hint))

    result = evaluate_plan(policy_steps, context)
    if result.decision in (Decision.BLOCK, Decision.DENY):
        raise PermissionError(f"workflow rejected by policy: {result.decision.value}/{result.reason.value}")
    # Never auto-activate extracted workflows; explicit preview confirmation is mandatory.
    return WorkflowDraft(
        workflow_id=wf_id,
        version=wf_ver,
        steps=tuple(steps),
        policy_decision=result.decision,
        active=False,
        requires_preview_confirmation=True,
    )


# ---------------------------------------------------------------------------
# F24 · Proactive suggestion engine (quiet hours, once-per-occurrence, dismiss)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProactiveCandidate:
    suggestion_id: str
    occurrence_key: str
    title: str
    due_ms: int


class ProactiveSuggester:
    """Suggests due items once, respects local quiet hours, and supports dismissal."""

    def __init__(
        self,
        *,
        timezone: str = DEFAULT_TIMEZONE,
        quiet_start_hour: int = 22,
        quiet_end_hour: int = 7,
    ) -> None:
        self._tz = ZoneInfo(timezone)
        if not (0 <= quiet_start_hour <= 23 and 0 <= quiet_end_hour <= 23):
            raise ValueError("quiet hours must be in 0..23")
        self._quiet_start = time(hour=quiet_start_hour)
        self._quiet_end = time(hour=quiet_end_hour)
        self._emitted: set[str] = set()
        self._dismissed: set[str] = set()

    def is_quiet_hours(self, now_ms: int) -> bool:
        _require_int(now_ms, "now_ms", minimum=0)
        local_time = datetime.fromtimestamp(now_ms / 1000.0, tz=self._tz).time()
        if self._quiet_start == self._quiet_end:
            return False
        if self._quiet_start < self._quiet_end:
            return self._quiet_start <= local_time < self._quiet_end
        return local_time >= self._quiet_start or local_time < self._quiet_end

    def dismiss(self, occurrence_key: str) -> None:
        key = _require_non_empty_str(occurrence_key, "occurrence_key")
        self._dismissed.add(key)

    def select_due(
        self,
        candidates: Iterable[ProactiveCandidate],
        *,
        now_ms: int,
    ) -> tuple[ProactiveCandidate, ...]:
        if self.is_quiet_hours(now_ms):
            return ()
        selected: list[ProactiveCandidate] = []
        for item in candidates:
            if type(item) is not ProactiveCandidate:
                raise TypeError("candidate must be a ProactiveCandidate")
            if item.due_ms > now_ms:
                continue
            if item.occurrence_key in self._dismissed or item.occurrence_key in self._emitted:
                continue
            self._emitted.add(item.occurrence_key)
            selected.append(item)
        return tuple(selected)
