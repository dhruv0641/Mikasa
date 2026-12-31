from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
import hashlib
import heapq
import json
import re
from types import MappingProxyType
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from brain.policy import (
    ActionClass,
    Decision,
    PolicyContext,
    PolicyResult,
    Reason,
    classify_prohibited_alias,
    evaluate_action,
)

MAX_PLAN_STEPS = 8
MAX_TOOL_TIMEOUT_MS = 60_000

_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")

PROHIBITED_ACTION_CLASSES: frozenset[ActionClass] = frozenset(
    {
        ActionClass.PURCHASE,
        ActionClass.FINANCIAL_TRANSACTION,
        ActionClass.SECURITY_SETTING_CHANGE,
    }
)

OP_TO_ACTION_CLASS: Mapping[str, ActionClass] = MappingProxyType(
    {
        "alarm.set": ActionClass.LOCAL_REMINDER,
        "reminder.set": ActionClass.LOCAL_REMINDER,
        "chat.reply": ActionClass.MESSAGE_SEND,
        "message.draft": ActionClass.LOCAL_DRAFT,
        "message.send": ActionClass.MESSAGE_SEND,
        "mail.send": ActionClass.EMAIL_SEND,
        "screen.explain": ActionClass.SCREEN_CAPTURE,
        "research.lookup": ActionClass.PUBLIC_SEARCH,
        "app.open": ActionClass.APP_LAUNCH,
        "file.read": ActionClass.LOCAL_READ,
        "file.write": ActionClass.FILE_MUTATION,
        "file.upload": ActionClass.UPLOAD,
    }
)


def _validate_uuid(value: str) -> str:
    if not _UUID_RE.fullmatch(value):
        raise ValueError("value must be a canonical UUID string")
    UUID(value)
    return value


def _validate_sha256(value: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError("value must be 64 lowercase hex characters")
    return value


def _validate_token(value: str) -> str:
    if not value or value != value.strip() or _CTRL_RE.search(value):
        raise ValueError("value must be a non-empty trimmed string without control characters")
    return value


StrictUUID = Annotated[str, AfterValidator(_validate_uuid)]
Sha256Hex = Annotated[str, AfterValidator(_validate_sha256)]
NonEmptyToken = Annotated[str, Field(min_length=1, max_length=128), AfterValidator(_validate_token)]
AppId = Annotated[str, Field(min_length=1, max_length=128), AfterValidator(_validate_token)]
ContactId = Annotated[str, Field(min_length=1, max_length=128), AfterValidator(_validate_token)]
FolderHandle = Annotated[str, Field(min_length=1, max_length=256), AfterValidator(_validate_token)]
ApprovedDestination = Annotated[
    str, Field(min_length=1, max_length=256), AfterValidator(_validate_token)
]
InstantMs = Annotated[int, Field(strict=True, ge=0)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class EffectClass(Enum):
    READ_ONLY = "read_only"
    LOCAL_DRAFT = "local_draft"
    MUTATING = "mutating"
    EXTERNAL_SEND = "external_send"
    UPLOAD = "upload"
    CAPTURE = "capture"


VERIFIER_REQUIRED_EFFECTS: frozenset[EffectClass] = frozenset(
    {EffectClass.MUTATING, EffectClass.EXTERNAL_SEND, EffectClass.UPLOAD}
)

_DECISION_SEVERITY: dict[Decision, int] = {
    Decision.ALLOW: 0,
    Decision.ASK: 1,
    Decision.DENY: 2,
    Decision.BLOCK: 3,
}


_TARGET_ARG_FIELDS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "app.open": ("app_id",),
        "screen.explain": ("app_id",),
        "file.upload": ("destination", "folder"),
        "file.read": ("folder",),
        "file.write": ("folder",),
        "mail.send": ("recipient",),
        "message.send": ("contact_id",),
        "chat.reply": ("contact_id",),
        "message.draft": ("contact_id",),
    }
)


def _is_prohibited_str(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return classify_prohibited_alias(str.__str__(value)) is not None


def _has_prohibited_target_arg(tool_id: str, args: Mapping[str, Any] | BaseModel) -> bool:
    fields = _TARGET_ARG_FIELDS.get(tool_id)
    if not fields:
        return False
    for field in fields:
        value = args.get(field) if isinstance(args, Mapping) else getattr(args, field, None)
        if _is_prohibited_str(value):
            return True
    return False


class RegistryError(Exception):
    pass


class DuplicateEffectError(RegistryError, ValueError):
    pass


class ProhibitedToolError(RegistryError):
    pass


class NonZeroCostError(RegistryError):
    pass


class DuplicateToolError(RegistryError):
    pass


class UnknownToolError(RegistryError):
    pass


class VersionMismatchError(RegistryError):
    pass


class DuplicateAgentError(RegistryError):
    pass


class UnknownAgentError(RegistryError):
    pass


class AgentToolForbiddenError(RegistryError):
    pass


class ExecutionPermissionError(RegistryError):
    pass


class PlanValidationError(RegistryError):
    pass


class DuplicateStepError(PlanValidationError):
    pass


class UnknownDependencyError(PlanValidationError):
    pass


class CycleError(PlanValidationError):
    pass


class SelfDependencyError(CycleError):
    pass


class TimeoutExceededError(PlanValidationError):
    pass


class MissingVerifierError(PlanValidationError):
    pass


class ArgumentValidationError(PlanValidationError):
    pass


class PolicyRejectedError(PlanValidationError):
    def __init__(self, step_id: str, decision: Decision, reason: Reason) -> None:
        self.step_id = step_id
        self.decision = decision
        self.reason = reason
        super().__init__(f"step {step_id!r} rejected: {decision.value} ({reason.value})")


class SyntheticTimeoutError(RegistryError, TimeoutError):
    pass


def resolve_op_action(op: object) -> ActionClass | None:
    if type(op) is not str:
        return None
    action = OP_TO_ACTION_CLASS.get(op)
    if action is None or action in PROHIBITED_ACTION_CLASSES:
        return None
    return action


def _require_strict_model(model: object, field: str) -> None:
    if not isinstance(model, type) or not issubclass(model, BaseModel):
        raise TypeError(f"{field} must be a Pydantic BaseModel subclass")
    config = getattr(model, "model_config", {})
    if (
        config.get("extra") != "forbid"
        or config.get("strict") is not True
        or config.get("frozen") is not True
    ):
        raise ValueError(f"{field} must set ConfigDict(extra='forbid', strict=True, frozen=True)")


@dataclass(frozen=True, slots=True)
class AgentSpec:
    agent_id: str
    allowed_tools: frozenset[str]
    can_execute: bool = False

    def __post_init__(self) -> None:
        if type(self.agent_id) is not str:
            raise TypeError("agent_id must be a str")
        _validate_token(self.agent_id)
        if type(self.allowed_tools) is not frozenset:
            raise TypeError("allowed_tools must be a frozenset of non-empty trimmed strings")
        for tool_id in self.allowed_tools:
            if type(tool_id) is not str:
                raise TypeError("allowed_tools must be a frozenset of non-empty trimmed strings")
            _validate_token(tool_id)
        if type(self.can_execute) is not bool:
            raise TypeError("can_execute must be a bool")


class AgentRegistry:
    def __init__(self, specs: tuple[AgentSpec, ...] = ()) -> None:
        self._agents: dict[str, AgentSpec] = {}
        for spec in specs:
            self.register(spec)

    @classmethod
    def default(
        cls,
        *,
        executor_tools: frozenset[str] = frozenset(),
        verifier_tools: frozenset[str] = frozenset(),
    ) -> "AgentRegistry":
        return cls(
            (
                AgentSpec("orchestrator", frozenset(), can_execute=False),
                AgentSpec("planner", frozenset(), can_execute=False),
                AgentSpec("security", frozenset(), can_execute=False),
                AgentSpec("executor", executor_tools, can_execute=True),
                AgentSpec("verifier", verifier_tools, can_execute=False),
            )
        )

    def register(self, spec: AgentSpec) -> None:
        if type(spec) is not AgentSpec:
            raise TypeError("spec must be an AgentSpec")
        if spec.agent_id in self._agents:
            raise DuplicateAgentError(f"agent {spec.agent_id!r} is already registered")
        if spec.can_execute and spec.agent_id != "executor":
            raise ExecutionPermissionError("only agent 'executor' may have can_execute=True")
        self._agents[spec.agent_id] = spec

    def get(self, agent_id: str) -> AgentSpec:
        if type(agent_id) is not str or agent_id not in self._agents:
            raise UnknownAgentError(f"unknown agent {agent_id!r}")
        return self._agents[agent_id]

    def list_specs(self) -> tuple[AgentSpec, ...]:
        return tuple(self._agents.values())


@dataclass(frozen=True, slots=True)
class ToolSpec:
    tool_id: str
    version: int
    action_class: ActionClass
    effect_class: EffectClass
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    timeout_ms: int
    verifier_tool_id: str | None = None
    cost_paise: int = 0

    def __post_init__(self) -> None:
        if type(self.tool_id) is not str:
            raise TypeError("tool_id must be a str")
        _validate_token(self.tool_id)
        if type(self.version) is not int or self.version < 1:
            raise ValueError("version must be a strict positive int")
        if type(self.action_class) is not ActionClass:
            raise TypeError("action_class must be an ActionClass")
        if (
            self.action_class in PROHIBITED_ACTION_CLASSES
            or classify_prohibited_alias(self.tool_id) is not None
        ):
            raise ProhibitedToolError(f"tool {self.tool_id!r} is prohibited")
        if type(self.effect_class) is not EffectClass:
            raise TypeError("effect_class must be an EffectClass")
        _require_strict_model(self.input_model, "input_model")
        _require_strict_model(self.output_model, "output_model")
        if type(self.timeout_ms) is not int or not 1 <= self.timeout_ms <= MAX_TOOL_TIMEOUT_MS:
            raise ValueError(f"timeout_ms must be a strict int in 1..{MAX_TOOL_TIMEOUT_MS}")
        if self.verifier_tool_id is not None:
            if type(self.verifier_tool_id) is not str:
                raise TypeError("verifier_tool_id must be a str or None")
            _validate_token(self.verifier_tool_id)
        if type(self.cost_paise) is not int or self.cost_paise != 0:
            raise NonZeroCostError("M1 tools must have strict cost_paise == 0")


class ToolRegistry:
    def __init__(self, specs: tuple[ToolSpec, ...] = ()) -> None:
        self._tools: dict[tuple[str, int], ToolSpec] = {}
        self._versions: dict[str, set[int]] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: ToolSpec) -> None:
        if type(spec) is not ToolSpec:
            raise TypeError("spec must be a ToolSpec")
        key = (spec.tool_id, spec.version)
        if key in self._tools:
            raise DuplicateToolError(f"tool {spec.tool_id!r} v{spec.version} already registered")
        self._tools[key] = spec
        self._versions.setdefault(spec.tool_id, set()).add(spec.version)

    def get(self, tool_id: str, version: int) -> ToolSpec:
        if type(tool_id) is not str:
            raise UnknownToolError(f"unknown tool {tool_id!r}")
        if tool_id not in self._versions:
            raise UnknownToolError(f"unknown tool {tool_id!r}")
        if type(version) is not int or version not in self._versions[tool_id]:
            available = sorted(self._versions[tool_id])
            raise VersionMismatchError(
                f"tool {tool_id!r} version {version!r} mismatch; registered={available}"
            )
        return self._tools[(tool_id, version)]

    def get_verifier(self, verifier_tool_id: str) -> ToolSpec | None:
        if type(verifier_tool_id) is not str:
            return None
        versions = self._versions.get(verifier_tool_id)
        if not versions:
            return None
        return self._tools[(verifier_tool_id, max(versions))]

    def list_specs(self) -> tuple[ToolSpec, ...]:
        return tuple(self._tools.values())


class PlanStep(StrictModel):
    step_id: NonEmptyToken
    depends_on: list[NonEmptyToken] = Field(default_factory=list)
    tool_id: NonEmptyToken
    tool_version: int = Field(ge=1)
    agent_id: NonEmptyToken
    args: dict[str, Any]
    timeout_ms: int = Field(ge=1, le=MAX_TOOL_TIMEOUT_MS)
    target_hint: str | None = None


class ActionPlan(StrictModel):
    steps: list[PlanStep] = Field(min_length=1, max_length=MAX_PLAN_STEPS)


@dataclass(frozen=True, slots=True)
class ValidatedStep:
    step_id: str
    tool_id: str
    tool_version: int
    action_class: ActionClass
    effect_class: EffectClass
    agent_id: str
    args: BaseModel
    timeout_ms: int
    depends_on: tuple[str, ...]
    verifier_tool_id: str | None
    policy_result: PolicyResult
    target_hint: str | None = None


@dataclass(frozen=True, slots=True)
class ValidatedPlan:
    steps: Mapping[str, ValidatedStep]
    execution_order: tuple[str, ...]
    requires_approval: bool
    ask_step_ids: tuple[str, ...]
    policy_results: Mapping[str, PolicyResult]


def _topological_order(step_map: dict[str, PlanStep]) -> tuple[str, ...]:
    in_degree: dict[str, int] = {}
    dependents: dict[str, list[str]] = {step_id: [] for step_id in step_map}

    for step_id, step in step_map.items():
        unique_deps = set(step.depends_on)
        in_degree[step_id] = len(unique_deps)
        for dep_id in unique_deps:
            if dep_id == step_id:
                raise SelfDependencyError(f"step {step_id!r} cannot depend on itself")
            if dep_id not in step_map:
                raise UnknownDependencyError(f"step {step_id!r} depends on unknown {dep_id!r}")
            dependents[dep_id].append(step_id)

    ready = [step_id for step_id, degree in in_degree.items() if degree == 0]
    heapq.heapify(ready)
    order: list[str] = []

    while ready:
        current = heapq.heappop(ready)
        order.append(current)
        for nxt in dependents[current]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(ready, nxt)

    if len(order) != len(step_map):
        raise CycleError("action plan contains a dependency cycle")
    return tuple(order)


def validate_plan(
    plan: ActionPlan,
    tool_registry: ToolRegistry,
    agent_registry: AgentRegistry,
    policy_context: PolicyContext,
) -> ValidatedPlan:
    if type(plan) is not ActionPlan:
        raise PlanValidationError("plan must be an ActionPlan")
    if type(plan.steps) is not list or not 1 <= len(plan.steps) <= MAX_PLAN_STEPS:
        raise PlanValidationError(f"plan must contain 1..{MAX_PLAN_STEPS} steps")

    # Pre-pass: detect permanently blocked tools, target hints, and target-bearing args
    # before raising lookup, validation, timeout, agent, or verifier errors.
    for step in plan.steps:
        if type(step) is not PlanStep:
            raise PlanValidationError("every step must be a PlanStep")
        if type(step.step_id) is not str:
            raise PlanValidationError("step_id must be a str")
        try:
            _validate_token(step.step_id)
        except ValueError as exc:
            raise PlanValidationError(f"invalid step_id {step.step_id!r}") from exc
        if (
            _is_prohibited_str(step.tool_id)
            or _is_prohibited_str(step.target_hint)
            or (
                isinstance(step.tool_id, str)
                and isinstance(step.args, Mapping)
                and _has_prohibited_target_arg(str.__str__(step.tool_id), step.args)
            )
        ):
            raise PolicyRejectedError(step.step_id, Decision.BLOCK, Reason.ACTION_BLOCKED)

    step_map: dict[str, PlanStep] = {}
    for step in plan.steps:
        if type(step.tool_id) is not str or type(step.agent_id) is not str:
            raise PlanValidationError(f"step {step.step_id!r} tool_id and agent_id must be str")
        if type(step.depends_on) is not list or any(type(dep) is not str for dep in step.depends_on):
            raise PlanValidationError(f"step {step.step_id!r} depends_on must be a list of str")
        if type(step.timeout_ms) is not int or step.timeout_ms < 1:
            raise PlanValidationError(
                f"step {step.step_id!r} timeout_ms must be a strict positive int"
            )
        if step.target_hint is not None and (
            type(step.target_hint) is not str
            or len(step.target_hint) > 256
            or _CTRL_RE.search(step.target_hint) is not None
        ):
            raise PlanValidationError(
                f"step {step.step_id!r} target_hint must be None or a control-free str <= 256 chars"
            )
        if step.step_id in step_map:
            raise DuplicateStepError(f"duplicate step_id {step.step_id!r}")
        step_map[step.step_id] = step

    execution_order = _topological_order(step_map)

    validated_steps: dict[str, ValidatedStep] = {}
    policy_results: dict[str, PolicyResult] = {}
    ask_step_ids: list[str] = []
    worst_rejection: tuple[str, PolicyResult] | None = None

    for step_id in execution_order:
        step = step_map[step_id]
        tool = tool_registry.get(step.tool_id, step.tool_version)
        if type(step.timeout_ms) is not int or not 1 <= step.timeout_ms <= tool.timeout_ms:
            raise TimeoutExceededError(
                f"step {step_id!r} timeout_ms={step.timeout_ms} exceeds tool limit {tool.timeout_ms}"
            )
        agent = agent_registry.get(step.agent_id)
        if step.tool_id not in agent.allowed_tools:
            raise AgentToolForbiddenError(
                f"agent {step.agent_id!r} is not allowed to use tool {step.tool_id!r}"
            )
        if tool.effect_class in VERIFIER_REQUIRED_EFFECTS:
            if tool.verifier_tool_id is None:
                raise MissingVerifierError(f"tool {tool.tool_id!r} requires a verifier_tool_id")
            verifier = tool_registry.get_verifier(tool.verifier_tool_id)
            if verifier is None or verifier.effect_class is not EffectClass.READ_ONLY:
                raise MissingVerifierError(
                    f"verifier {tool.verifier_tool_id!r} for {tool.tool_id!r} is missing or not READ_ONLY"
                )

        try:
            validated_args = tool.input_model.model_validate(step.args, strict=True)
        except ValidationError as exc:
            raise ArgumentValidationError(f"invalid args for step {step_id!r}") from exc

        if _has_prohibited_target_arg(tool.tool_id, validated_args):
            raise PolicyRejectedError(step_id, Decision.BLOCK, Reason.ACTION_BLOCKED)

        result = evaluate_action(tool.action_class, policy_context, step.target_hint)
        step_expires_at_ms = getattr(validated_args, "expires_at_ms", None)
        if (
            result.decision not in (Decision.DENY, Decision.BLOCK)
            and type(step_expires_at_ms) is int
            and step_expires_at_ms <= policy_context.now_ms
        ):
            result = PolicyResult(Decision.DENY, Reason.REQUEST_EXPIRED)

        policy_results[step_id] = result
        if result.decision in (Decision.DENY, Decision.BLOCK):
            if (
                worst_rejection is None
                or _DECISION_SEVERITY[result.decision]
                > _DECISION_SEVERITY[worst_rejection[1].decision]
            ):
                worst_rejection = (step_id, result)
            continue
        if result.decision is Decision.ASK:
            ask_step_ids.append(step_id)

        validated_steps[step_id] = ValidatedStep(
            step_id=step_id,
            tool_id=tool.tool_id,
            tool_version=tool.version,
            action_class=tool.action_class,
            effect_class=tool.effect_class,
            agent_id=agent.agent_id,
            args=validated_args,
            timeout_ms=step.timeout_ms,
            depends_on=tuple(dict.fromkeys(step.depends_on)),
            verifier_tool_id=tool.verifier_tool_id,
            policy_result=result,
            target_hint=step.target_hint,
        )

    if worst_rejection is not None:
        rej_step_id, rej = worst_rejection
        raise PolicyRejectedError(rej_step_id, rej.decision, rej.reason)

    return ValidatedPlan(
        steps=MappingProxyType(validated_steps),
        execution_order=execution_order,
        requires_approval=bool(ask_step_ids),
        ask_step_ids=tuple(ask_step_ids),
        policy_results=MappingProxyType(policy_results),
    )


# --- Synthetic M1 tool contracts (in-memory only; zero real side effects) ---


class AlarmSetArgs(StrictModel):
    alarm_id: StrictUUID
    trigger_at_ms: InstantMs
    label: NonEmptyToken


class AlarmSetResult(StrictModel):
    alarm_id: StrictUUID
    state: Literal["scheduled"]
    receipt_digest: Sha256Hex


class ReminderSetArgs(StrictModel):
    reminder_id: StrictUUID
    due_at_ms: InstantMs
    text_ref: StrictUUID
    timezone: NonEmptyToken


class ReminderSetResult(StrictModel):
    reminder_id: StrictUUID
    state: Literal["scheduled"]
    receipt_digest: Sha256Hex


class ChatReplyArgs(StrictModel):
    contact_id: ContactId
    thread_id: StrictUUID
    body_ref: StrictUUID


class ChatReplyResult(StrictModel):
    message_id: StrictUUID
    state: Literal["sent"]
    receipt_digest: Sha256Hex


class MessageDraftArgs(StrictModel):
    contact_id: ContactId
    body_ref: StrictUUID


class MessageDraftResult(StrictModel):
    draft_id: StrictUUID
    state: Literal["draft_ready"]
    receipt_digest: Sha256Hex


class MessageSendArgs(StrictModel):
    contact_id: ContactId
    body_ref: StrictUUID
    expires_at_ms: InstantMs


class MessageSendResult(StrictModel):
    message_id: StrictUUID
    state: Literal["sent"]
    receipt_digest: Sha256Hex


class MailSendArgs(StrictModel):
    recipient: ApprovedDestination
    subject_ref: StrictUUID
    body_ref: StrictUUID
    expires_at_ms: InstantMs


class MailSendResult(StrictModel):
    message_id: StrictUUID
    state: Literal["sent"]
    receipt_digest: Sha256Hex


class ScreenExplainArgs(StrictModel):
    app_id: AppId
    revision_id: StrictUUID


class ScreenExplainResult(StrictModel):
    revision_id: StrictUUID
    summary_ref: StrictUUID


class ResearchLookupArgs(StrictModel):
    query: NonEmptyToken
    max_results: int = Field(default=3, ge=1, le=10)


class ResearchLookupResult(StrictModel):
    result_count: int = Field(ge=0)
    digest: Sha256Hex


class AppOpenArgs(StrictModel):
    app_id: AppId


class AppOpenResult(StrictModel):
    app_id: AppId
    opened: bool


class FileReadArgs(StrictModel):
    folder: FolderHandle
    file_ref: StrictUUID


class FileReadResult(StrictModel):
    file_ref: StrictUUID
    digest: Sha256Hex
    size_bytes: int = Field(ge=0)


class FileWriteArgs(StrictModel):
    folder: FolderHandle
    file_ref: StrictUUID
    content_digest: Sha256Hex
    byte_length: int = Field(ge=0)


class FileWriteResult(StrictModel):
    file_ref: StrictUUID
    digest: Sha256Hex
    state: Literal["written"]


class FileUploadArgs(StrictModel):
    folder: FolderHandle
    file_ref: StrictUUID
    destination: ApprovedDestination
    content_digest: Sha256Hex
    byte_limit: int = Field(ge=1)
    expires_at_ms: InstantMs


class FileUploadResult(StrictModel):
    upload_id: StrictUUID
    digest: Sha256Hex
    state: Literal["uploaded"]


class VerifyArgs(StrictModel):
    effect_key: NonEmptyToken
    expected_digest: Sha256Hex


class VerifyResult(StrictModel):
    effect_key: NonEmptyToken
    verified: bool
    observed_digest: Sha256Hex | None = None


def _digest_payload(tool_id: str, args: BaseModel) -> str:
    encoded = json.dumps(
        {"tool_id": tool_id, "args": args.model_dump(mode="json")},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class SyntheticExecutor:
    """In-memory synthetic tool runner for M1 contract and fault testing."""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        agent_registry: AgentRegistry,
        handlers: Mapping[tuple[str, int], Callable[[BaseModel, str], dict[str, Any]]],
    ) -> None:
        self.tool_registry = tool_registry
        self.agent_registry = agent_registry
        self._handlers = MappingProxyType(dict(handlers))
        self.effects: dict[str, str] = {}
        self.invocations: list[tuple[str, int, str]] = []
        self.return_timeout = False
        self.fail_readback = False

    def execute(
        self,
        step: ValidatedStep,
        *,
        agent_id: str | None = None,
        effect_key: str | None = None,
        approved: bool = False,
    ) -> BaseModel:
        if type(step) is not ValidatedStep:
            raise TypeError("step must be a ValidatedStep")
        if agent_id is not None and agent_id != step.agent_id:
            raise ExecutionPermissionError(
                f"caller agent {agent_id!r} does not match step agent {step.agent_id!r}"
            )
        caller_id = step.agent_id if agent_id is None else agent_id
        agent = self.agent_registry.get(caller_id)
        if agent.agent_id != "executor" or not agent.can_execute:
            raise ExecutionPermissionError("only agent 'executor' may invoke tool handlers")
        if _is_prohibited_str(step.tool_id) or _is_prohibited_str(step.target_hint):
            raise PolicyRejectedError(step.step_id, Decision.BLOCK, Reason.ACTION_BLOCKED)
        if step.tool_id not in agent.allowed_tools:
            raise AgentToolForbiddenError(
                f"agent {caller_id!r} is not allowed to execute {step.tool_id!r}"
            )

        tool = self.tool_registry.get(step.tool_id, step.tool_version)
        if tool.action_class in PROHIBITED_ACTION_CLASSES or _has_prohibited_target_arg(
            tool.tool_id, step.args
        ):
            raise PolicyRejectedError(step.step_id, Decision.BLOCK, Reason.ACTION_BLOCKED)
        if step.policy_result.decision not in (Decision.ALLOW, Decision.ASK):
            raise PolicyRejectedError(
                step.step_id, step.policy_result.decision, step.policy_result.reason
            )
        if step.policy_result.decision is Decision.ASK and approved is not True:
            raise PolicyRejectedError(step.step_id, Decision.ASK, step.policy_result.reason)

        if not isinstance(step.args, BaseModel):
            raise TypeError("step.args must be a StrictModel")
        validated_args = tool.input_model.model_validate(step.args.model_dump(), strict=True)
        if _has_prohibited_target_arg(tool.tool_id, validated_args):
            raise PolicyRejectedError(step.step_id, Decision.BLOCK, Reason.ACTION_BLOCKED)
        handler = self._handlers.get((tool.tool_id, tool.version))
        if handler is None:
            raise UnknownToolError(f"no handler for {tool.tool_id!r} v{tool.version}")

        key = step.step_id if effect_key is None else effect_key
        if key in self.effects:
            raise DuplicateEffectError(f"effect_key {key!r} has already been recorded")
        digest = _digest_payload(tool.tool_id, validated_args)
        self.invocations.append((tool.tool_id, tool.version, key))
        raw_output = handler(validated_args, digest)
        output = tool.output_model.model_validate(raw_output, strict=True)

        receipt = getattr(output, "receipt_digest", None) or getattr(output, "digest", None)
        if type(receipt) is str and tool.effect_class in VERIFIER_REQUIRED_EFFECTS:
            # Record before raising timeout to simulate an ambiguous post-dispatch effect.
            self.effects[key] = receipt
        if self.return_timeout:
            raise SyntheticTimeoutError(f"synthetic timeout after dispatch for {tool.tool_id!r}")
        return output

    def verify_effect(self, effect_key: str, expected_digest: str) -> VerifyResult:
        args = VerifyArgs.model_validate(
            {"effect_key": effect_key, "expected_digest": expected_digest},
            strict=True,
        )
        if self.fail_readback:
            return VerifyResult(effect_key=args.effect_key, verified=False, observed_digest=None)
        observed = self.effects.get(args.effect_key)
        return VerifyResult(
            effect_key=args.effect_key,
            verified=observed == args.expected_digest,
            observed_digest=observed,
        )


def build_synthetic_registry() -> tuple[ToolRegistry, AgentRegistry, SyntheticExecutor]:
    specs = (
        ToolSpec(
            "alarm.set", 1, OP_TO_ACTION_CLASS["alarm.set"], EffectClass.MUTATING,
            AlarmSetArgs, AlarmSetResult, 5_000, verifier_tool_id="synthetic.verify",
        ),
        ToolSpec(
            "reminder.set", 1, OP_TO_ACTION_CLASS["reminder.set"], EffectClass.MUTATING,
            ReminderSetArgs, ReminderSetResult, 5_000, verifier_tool_id="synthetic.verify",
        ),
        ToolSpec(
            "chat.reply", 1, OP_TO_ACTION_CLASS["chat.reply"], EffectClass.EXTERNAL_SEND,
            ChatReplyArgs, ChatReplyResult, 5_000, verifier_tool_id="synthetic.verify",
        ),
        ToolSpec(
            "message.draft", 1, OP_TO_ACTION_CLASS["message.draft"], EffectClass.LOCAL_DRAFT,
            MessageDraftArgs, MessageDraftResult, 5_000,
        ),
        ToolSpec(
            "message.send", 1, OP_TO_ACTION_CLASS["message.send"], EffectClass.EXTERNAL_SEND,
            MessageSendArgs, MessageSendResult, 5_000, verifier_tool_id="synthetic.verify",
        ),
        ToolSpec(
            "mail.send", 1, OP_TO_ACTION_CLASS["mail.send"], EffectClass.EXTERNAL_SEND,
            MailSendArgs, MailSendResult, 5_000, verifier_tool_id="synthetic.verify",
        ),
        ToolSpec(
            "screen.explain", 1, OP_TO_ACTION_CLASS["screen.explain"], EffectClass.CAPTURE,
            ScreenExplainArgs, ScreenExplainResult, 5_000,
        ),
        ToolSpec(
            "research.lookup", 1, OP_TO_ACTION_CLASS["research.lookup"], EffectClass.READ_ONLY,
            ResearchLookupArgs, ResearchLookupResult, 5_000,
        ),
        ToolSpec(
            "app.open", 1, OP_TO_ACTION_CLASS["app.open"], EffectClass.READ_ONLY,
            AppOpenArgs, AppOpenResult, 5_000,
        ),
        ToolSpec(
            "file.read", 1, OP_TO_ACTION_CLASS["file.read"], EffectClass.READ_ONLY,
            FileReadArgs, FileReadResult, 5_000,
        ),
        ToolSpec(
            "file.write", 1, OP_TO_ACTION_CLASS["file.write"], EffectClass.MUTATING,
            FileWriteArgs, FileWriteResult, 5_000, verifier_tool_id="synthetic.verify",
        ),
        ToolSpec(
            "file.upload", 1, OP_TO_ACTION_CLASS["file.upload"], EffectClass.UPLOAD,
            FileUploadArgs, FileUploadResult, 5_000, verifier_tool_id="synthetic.verify",
        ),
        ToolSpec(
            "synthetic.verify", 1, ActionClass.LOCAL_READ, EffectClass.READ_ONLY,
            VerifyArgs, VerifyResult, 5_000,
        ),
    )

    tool_registry = ToolRegistry(specs)
    agent_registry = AgentRegistry.default(
        executor_tools=frozenset(OP_TO_ACTION_CLASS.keys()),
        verifier_tools=frozenset({"synthetic.verify"}),
    )

    handlers: dict[tuple[str, int], Callable[[BaseModel, str], dict[str, Any]]] = {
        ("alarm.set", 1): lambda a, d: {
            "alarm_id": a.alarm_id, "state": "scheduled", "receipt_digest": d,
        },
        ("reminder.set", 1): lambda a, d: {
            "reminder_id": a.reminder_id, "state": "scheduled", "receipt_digest": d,
        },
        ("chat.reply", 1): lambda a, d: {
            "message_id": a.thread_id, "state": "sent", "receipt_digest": d,
        },
        ("message.draft", 1): lambda a, d: {
            "draft_id": a.body_ref, "state": "draft_ready", "receipt_digest": d,
        },
        ("message.send", 1): lambda a, d: {
            "message_id": a.body_ref, "state": "sent", "receipt_digest": d,
        },
        ("mail.send", 1): lambda a, d: {
            "message_id": a.body_ref, "state": "sent", "receipt_digest": d,
        },
        ("screen.explain", 1): lambda a, d: {
            "revision_id": a.revision_id, "summary_ref": a.revision_id,
        },
        ("research.lookup", 1): lambda a, d: {
            "result_count": min(a.max_results, 2), "digest": d,
        },
        ("app.open", 1): lambda a, d: {"app_id": a.app_id, "opened": True},
        ("file.read", 1): lambda a, d: {"file_ref": a.file_ref, "digest": d, "size_bytes": 128},
        ("file.write", 1): lambda a, d: {
            "file_ref": a.file_ref, "digest": a.content_digest, "state": "written",
        },
        ("file.upload", 1): lambda a, d: {
            "upload_id": a.file_ref, "digest": a.content_digest, "state": "uploaded",
        },
    }

    executor = SyntheticExecutor(tool_registry, agent_registry, handlers)
    return tool_registry, agent_registry, executor
