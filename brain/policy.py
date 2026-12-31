from dataclasses import dataclass
from enum import Enum


class ActionClass(str, Enum):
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


class Decision(str, Enum):
    ALLOW = "allow"
    ASK = "ask"
    BLOCK = "block"
    DENY = "deny"


class Reason(str, Enum):
    PERMITTED = "permitted"
    APPROVAL_REQUIRED = "approval_required"
    ACTION_BLOCKED = "action_blocked"
    AUTHENTICATION_REQUIRED = "authentication_required"
    STALE_POLICY = "stale_policy"
    MISSING_SCOPE = "missing_scope"
    STALE_TARGET = "stale_target"
    STANDING_RULE_REQUIRED = "standing_rule_required"
    UNKNOWN_ACTION = "unknown_action"
    INVALID_CONTEXT = "invalid_context"


@dataclass(frozen=True)
class PolicyContext:
    authenticated: bool
    policy_current: bool
    scope_valid: bool
    target_current: bool
    standing_rule_valid: bool


@dataclass(frozen=True)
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


def evaluate_action(
    action: ActionClass | str,
    context: PolicyContext,
) -> PolicyResult:
    if not isinstance(action, ActionClass):
        return PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION)
    if not isinstance(context, PolicyContext) or any(
        type(value) is not bool
        for value in (
            context.authenticated,
            context.policy_current,
            context.scope_valid,
            context.target_current,
            context.standing_rule_valid,
        )
    ):
        return PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT)
    if not context.authenticated:
        return PolicyResult(Decision.DENY, Reason.AUTHENTICATION_REQUIRED)
    if not context.policy_current:
        return PolicyResult(Decision.DENY, Reason.STALE_POLICY)
    if action in _BLOCKED:
        return PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED)
    if not context.scope_valid:
        return PolicyResult(Decision.DENY, Reason.MISSING_SCOPE)
    if not context.target_current:
        return PolicyResult(Decision.DENY, Reason.STALE_TARGET)
    if action in _ASK:
        return PolicyResult(Decision.ASK, Reason.APPROVAL_REQUIRED)
    if action is ActionClass.LOCAL_REMINDER and not context.standing_rule_valid:
        return PolicyResult(Decision.ASK, Reason.STANDING_RULE_REQUIRED)
    if action in _ALLOW or action is ActionClass.LOCAL_REMINDER:
        return PolicyResult(Decision.ALLOW, Reason.PERMITTED)
    return PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION)
