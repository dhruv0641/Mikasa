from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
import re
import unicodedata
from urllib.parse import unquote


class ActionClass(Enum):
    APP_LAUNCH = "app_launch"
    LOCAL_READ = "local_read"
    PUBLIC_SEARCH = "public_search"
    LOCAL_DRAFT = "local_draft"
    LOCAL_REMINDER = "local_reminder"
    READ_NOTIFICATIONS = "read_notifications"
    SCREEN_CAPTURE = "screen_capture"
    FILE_MUTATION = "file_mutation"
    TERMINAL_EXECUTION = "terminal_execution"
    EMAIL_SEND = "email_send"
    MESSAGE_SEND = "message_send"
    UPLOAD = "upload"
    SOFTWARE_INSTALL = "software_install"
    SYSTEM_CHANGE = "system_change"
    CALENDAR_INVITATION = "calendar_invitation"
    WORKFLOW_ACTIVATION = "workflow_activation"
    PURCHASE = "purchase"
    FINANCIAL_TRANSACTION = "financial_transaction"
    SECURITY_SETTING_CHANGE = "security_setting_change"


class Decision(Enum):
    ALLOW = "allow"
    ASK = "ask"
    BLOCK = "block"
    DENY = "deny"


class Reason(Enum):
    PERMITTED = "permitted"
    APPROVAL_REQUIRED = "approval_required"
    ACTION_BLOCKED = "action_blocked"
    AUTHENTICATION_REQUIRED = "authentication_required"
    STALE_POLICY = "stale_policy"
    REQUEST_EXPIRED = "request_expired"
    MISSING_SCOPE = "missing_scope"
    UNAUTHORIZED_DESTINATION = "unauthorized_destination"
    STALE_TARGET = "stale_target"
    STANDING_RULE_REQUIRED = "standing_rule_required"
    EMERGENCY_STOPPED = "emergency_stopped"
    DEVICE_REVOKED = "device_revoked"
    UNKNOWN_ACTION = "unknown_action"
    INVALID_CONTEXT = "invalid_context"


@dataclass(frozen=True, slots=True)
class PolicyContext:
    authenticated: bool
    policy_current: bool
    scope_valid: bool
    target_current: bool
    standing_rule_valid: bool
    destination_authorized: bool
    emergency_stopped: bool
    device_revoked: bool
    now_ms: int
    expires_at_ms: int


@dataclass(frozen=True, slots=True)
class PolicyResult:
    decision: Decision
    reason: Reason


_BLOCKED = frozenset(
    {
        ActionClass.PURCHASE,
        ActionClass.FINANCIAL_TRANSACTION,
        ActionClass.SECURITY_SETTING_CHANGE,
    }
)
_ASK = frozenset(
    {
        ActionClass.READ_NOTIFICATIONS,
        ActionClass.SCREEN_CAPTURE,
        ActionClass.FILE_MUTATION,
        ActionClass.TERMINAL_EXECUTION,
        ActionClass.EMAIL_SEND,
        ActionClass.MESSAGE_SEND,
        ActionClass.UPLOAD,
        ActionClass.SOFTWARE_INSTALL,
        ActionClass.SYSTEM_CHANGE,
        ActionClass.CALENDAR_INVITATION,
        ActionClass.WORKFLOW_ACTIVATION,
    }
)
_ALLOW = frozenset(
    {
        ActionClass.APP_LAUNCH,
        ActionClass.LOCAL_READ,
        ActionClass.PUBLIC_SEARCH,
        ActionClass.LOCAL_DRAFT,
    }
)
_STANDING_RULE = frozenset({ActionClass.LOCAL_REMINDER})

_PARTITIONS = (_BLOCKED, _ASK, _ALLOW, _STANDING_RULE)
assert sum(len(part) for part in _PARTITIONS) == len(ActionClass) and (
    frozenset().union(*_PARTITIONS) == frozenset(ActionClass)
), "ActionClass partitions must be pairwise disjoint and exhaustive"

_SEP_RE = re.compile(r"[\s./:\\_\-\x00]+")
_TOKEN_SPLIT_RE = re.compile(r"[\s'\"()\[\]{},;|&=?#\x00]+")
_PATH_SPLIT_RE = re.compile(r"[/\\]+")
_EXE_EXTENSIONS = (".exe", ".ps1", ".bat", ".cmd", ".sh")

_PROHIBITED_ALIASES: dict[str, ActionClass] = {
    "purchase": ActionClass.PURCHASE,
    "purchase_submit": ActionClass.PURCHASE,
    "buy_now": ActionClass.PURCHASE,
    "checkout": ActionClass.PURCHASE,
    "order_place": ActionClass.PURCHASE,
    "financial_transaction": ActionClass.FINANCIAL_TRANSACTION,
    "upi_pay": ActionClass.FINANCIAL_TRANSACTION,
    "pay_now": ActionClass.FINANCIAL_TRANSACTION,
    "transfer_funds": ActionClass.FINANCIAL_TRANSACTION,
    "bank_transfer": ActionClass.FINANCIAL_TRANSACTION,
    "bill_pay": ActionClass.FINANCIAL_TRANSACTION,
    "send_money": ActionClass.FINANCIAL_TRANSACTION,
    "security_setting_change": ActionClass.SECURITY_SETTING_CHANGE,
    "disable_firewall": ActionClass.SECURITY_SETTING_CHANGE,
    "security_disable": ActionClass.SECURITY_SETTING_CHANGE,
    "chmod_firewall": ActionClass.SECURITY_SETTING_CHANGE,
    "ms_settings_windowsdefender": ActionClass.SECURITY_SETTING_CHANGE,
    "ms_settings_privacy": ActionClass.SECURITY_SETTING_CHANGE,
    "modify_permissions": ActionClass.SECURITY_SETTING_CHANGE,
    "grant_admin": ActionClass.SECURITY_SETTING_CHANGE,
    "install_root_ca": ActionClass.SECURITY_SETTING_CHANGE,
}

_PROHIBITED_ALIASES_COMPACT: dict[str, ActionClass] = {
    key.replace("_", ""): action_class for key, action_class in _PROHIBITED_ALIASES.items()
}

_PROHIBITED_PREFIXES: tuple[tuple[str, ActionClass], ...] = (
    ("upi_pay_", ActionClass.FINANCIAL_TRANSACTION),
    ("ms_settings_windowsdefender_", ActionClass.SECURITY_SETTING_CHANGE),
    ("ms_settings_privacy_", ActionClass.SECURITY_SETTING_CHANGE),
)

_DECISION_SEVERITY: dict[Decision, int] = {
    Decision.ALLOW: 0,
    Decision.ASK: 1,
    Decision.DENY: 2,
    Decision.BLOCK: 3,
}


def _match_normalized_prohibited(text: str) -> ActionClass | None:
    normalized = _SEP_RE.sub("_", text).strip("_")
    if not normalized:
        return None
    exact = _PROHIBITED_ALIASES.get(normalized)
    if exact is not None:
        return exact
    compact = _PROHIBITED_ALIASES_COMPACT.get(normalized.replace("_", ""))
    if compact is not None:
        return compact
    for prefix, action_class in _PROHIBITED_PREFIXES:
        if normalized.startswith(prefix):
            return action_class
    return None


def _match_token_or_basename(token: str) -> ActionClass | None:
    matched = _match_normalized_prohibited(token)
    if matched is not None:
        return matched
    parts = [part for part in _PATH_SPLIT_RE.split(token) if part]
    if not parts:
        return None
    basename = parts[-1]
    for ext in _EXE_EXTENSIONS:
        if basename.endswith(ext):
            basename = basename[: -len(ext)]
            break
    if basename != token:
        return _match_normalized_prohibited(basename)
    return None


def classify_prohibited_alias(raw: object) -> ActionClass | None:
    # Defense-in-depth denylist only; NOT the sole §15 sandbox boundary.
    if type(raw) is not str:
        return None
    text = raw
    for _ in range(2):
        decoded = unquote(text)
        if decoded == text:
            break
        text = decoded
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf").strip().lower()
    if not text:
        return None
    matched = _match_normalized_prohibited(text)
    if matched is not None:
        return matched
    tokens = [token for token in _TOKEN_SPLIT_RE.split(text) if token]
    for token in tokens:
        matched = _match_token_or_basename(token)
        if matched is not None:
            return matched
    for size in (2, 3):
        for index in range(len(tokens) - size + 1):
            matched = _match_normalized_prohibited("_".join(tokens[index : index + size]))
            if matched is not None:
                return matched
    return None


def evaluate_action(
    action: object,
    context: object,
    target_hint: str | None = None,
) -> PolicyResult:
    if type(action) is not ActionClass:
        candidate = str.__str__(action) if isinstance(action, str) else action
        if classify_prohibited_alias(candidate) is not None:
            return PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED)
        return PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION)
    if action in _BLOCKED:
        return PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED)
    if target_hint is not None and type(target_hint) is not str:
        return PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT)
    if type(target_hint) is str and classify_prohibited_alias(target_hint) is not None:
        return PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED)
    if type(context) is not PolicyContext:
        return PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT)
    try:
        authenticated = context.authenticated
        policy_current = context.policy_current
        scope_valid = context.scope_valid
        target_current = context.target_current
        standing_rule_valid = context.standing_rule_valid
        destination_authorized = context.destination_authorized
        emergency_stopped = context.emergency_stopped
        device_revoked = context.device_revoked
        now_ms = context.now_ms
        expires_at_ms = context.expires_at_ms
    except AttributeError:
        return PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT)
    if any(
        type(value) is not bool
        for value in (
            authenticated,
            policy_current,
            scope_valid,
            target_current,
            standing_rule_valid,
            destination_authorized,
            emergency_stopped,
            device_revoked,
        )
    ) or any(type(value) is not int or value < 0 for value in (now_ms, expires_at_ms)):
        return PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT)
    if emergency_stopped:
        return PolicyResult(Decision.DENY, Reason.EMERGENCY_STOPPED)
    if device_revoked:
        return PolicyResult(Decision.DENY, Reason.DEVICE_REVOKED)
    if not authenticated:
        return PolicyResult(Decision.DENY, Reason.AUTHENTICATION_REQUIRED)
    if not policy_current:
        return PolicyResult(Decision.DENY, Reason.STALE_POLICY)
    if now_ms >= expires_at_ms:
        return PolicyResult(Decision.DENY, Reason.REQUEST_EXPIRED)
    if not scope_valid:
        return PolicyResult(Decision.DENY, Reason.MISSING_SCOPE)
    if not destination_authorized:
        return PolicyResult(Decision.DENY, Reason.UNAUTHORIZED_DESTINATION)
    if not target_current:
        return PolicyResult(Decision.DENY, Reason.STALE_TARGET)
    if action in _ASK:
        return PolicyResult(Decision.ASK, Reason.APPROVAL_REQUIRED)
    if action is ActionClass.LOCAL_REMINDER and not standing_rule_valid:
        return PolicyResult(Decision.ASK, Reason.STANDING_RULE_REQUIRED)
    if action in _ALLOW or action is ActionClass.LOCAL_REMINDER:
        return PolicyResult(Decision.ALLOW, Reason.PERMITTED)
    return PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION)


def evaluate_plan(
    steps: Sequence[tuple[object, str | None]],
    context: object,
) -> PolicyResult:
    if isinstance(steps, (str, bytes, bytearray)) or not isinstance(steps, Sequence):
        return PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT)
    most_restrictive: PolicyResult | None = None
    for step in steps:
        if type(step) is not tuple or len(step) != 2:
            return PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT)
        action, target_hint = step
        result = evaluate_action(action, context, target_hint)
        if (
            most_restrictive is None
            or _DECISION_SEVERITY[result.decision] > _DECISION_SEVERITY[most_restrictive.decision]
        ):
            most_restrictive = result
    return (
        most_restrictive
        if most_restrictive is not None
        else PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION)
    )
