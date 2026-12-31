"""Deterministic fast-path multilingual intent router.

The router only proposes a typed intent and optional op name. Enforcement remains
authoritative in brain/policy.py and brain/registry.py.
"""

from collections.abc import Mapping
from dataclasses import dataclass
import re
from types import MappingProxyType
import unicodedata

from brain.policy import classify_prohibited_alias

MAX_ROUTE_TEXT_LEN = 4096

ALLOWED_INTENTS: frozenset[str] = frozenset(
    {
        "alarm",
        "reminder",
        "open",
        "search",
        "block",
        "ask",
        "chat",
        "summarize",
        "clarify",
        "unknown",
    }
)

_EMPTY_SLOTS: Mapping[str, str] = MappingProxyType({})

_QUOTED_BLOCK_RE = re.compile(
    r"\"[^\"]*\"|“[^”]*”|`[^`]*`|(?<!\w)'[^']*'(?!\w)|(?<!\w)‘[^’]*’(?!\w)"
)
_SUMMARIZE_LEAD_RE = re.compile(
    r"^\s*(?:please\s+)?(?:summarize|summarise|summary|tl;?dr|"
    r"read\s+this\s+(?:email|message|note|text)|सारांश|સારાંશ)\b",
    re.IGNORECASE,
)
_UNCLOSED_TRAILING_QUOTE_RE = re.compile(r":\s*['\"“‘`].*$")
_CLAUSE_SPLIT_RE = re.compile(r"[.!?;।,]+|\b(?:and|then|but)\b", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")

_NEGATION_RE = re.compile(
    r"(?:\b(?:do\s+not|don't|dont|never|not|no|cancel|mat)\b|नहीं|मत|નહીં|ન(?=\s))",
    re.IGNORECASE,
)
_IMMEDIATE_NEG_PREFIX_RE = re.compile(
    r"(?:\b(?:do\s+not|don't|dont|never|not|no)\s+(?:ever\s+)?|नहीं\s*|मत\s*|નહીં\s*|ન\s+)$",
    re.IGNORECASE,
)
_NEGATED_TOKEN_RE = re.compile(
    r"\b(?:do\s+not|don't|dont|never|not|no)\s+(?:ever\s+)?\S+",
    re.IGNORECASE,
)

_SUMMARIZE_RE = re.compile(
    r"(?:\b(?:summarize|summarise|summary|tl;?dr)\b|सारांश|સારાંશ)",
    re.IGNORECASE,
)

_BLOCK_RE = re.compile(
    r"(?:\b(?:pay|upi|transfer\s+(?:money|funds)|send\s+money|bank\s+transfer|"
    r"pay\s+.*\bbill\b|wire\s+money|checkout|place\s+(?:an\s+)?order|"
    r"buy\s+(?:a|an|the|this|that|now)\b|purchase|"
    r"(?:disable|turn\s+off)\s+(?:the\s+)?(?:firewall|(?:windows\s+)?defender|antivirus|uac)|"
    r"change\s+security\s+settings?|install\s+(?:a\s+)?root\s+ca|"
    r"grant\s+admin|modify\s+permissions|chmod\s+firewall)\b|"
    r"पैसे\s*भेज|भुगतान|ચૂકવ|પૈસા\s*મોકલ|ફાયરવોલ\s*બંધ)",
    re.IGNORECASE,
)

_REPLY_OR_SEND_RE = re.compile(
    r"\b(?:reply|respond|message|text|email|mail|send)\b",
    re.IGNORECASE,
)
_AMBIGUOUS_RECIPIENT_RE = re.compile(
    r"\b(?:someone|somebody|anyone|whoever|do\s+not\s+know\s+who|"
    r"don't\s+know\s+who|not\s+sure\s+who|unknown\s+(?:person|contact|recipient))\b",
    re.IGNORECASE,
)

_FILE_MUTATION_RE = re.compile(
    r"\b(?:delete|remove|erase|rename|move|overwrite|modify|write|edit|upload)\b"
    r".*\b(?:file|files|document|folder|directory)\b",
    re.IGNORECASE,
)

_ALARM_NOUN_RE = re.compile(r"(?:\balarms?\b|अलार्म|એલાર્મ)", re.IGNORECASE)
_ALARM_VERB_OR_CUE_RE = re.compile(
    r"(?:\b(?:set|wake|put|add|schedule|create|lagao|laga|mukje|muk|muko|karje|kar|vage)\b|"
    r"लगा|सेट|रख|जगा|बजे|મૂક|સેટ|કર|રાખ|વાગ્યા)",
    re.IGNORECASE,
)

_REMINDER_RE = re.compile(
    r"(?:\b(?:remind(?:er)?|yaad)\b|याद\s*दिला|रिमाइंडर|યાદ\s*અપાવ|રિમાઇન્ડર)",
    re.IGNORECASE,
)

_TIME_CUE_RE = re.compile(
    r"(?:\b(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)|at\s+\d{1,2}|in\s+\d+\s*(?:min|mins|minute|minutes|"
    r"hour|hours|hr|hrs|day|days)|tomorrow|today|tonight|morning|evening|afternoon|"
    r"savare|kale|vage|kal|subah|shaam|baje)\b|"
    r"बजे|कल|सुबह|शाम|आज|વાગ્યા|કાલે|સવારે|સાંજે|આજે)",
    re.IGNORECASE,
)

_OPEN_APP_RE = re.compile(
    r"^\s*(?:please\s+)?(?:open|launch|start)\s+(?:the\s+|my\s+)?([a-z0-9._-]+)",
    re.IGNORECASE,
)
_SEARCH_RE = re.compile(
    r"\b(?:search|look\s+up|google|find\s+online)\b",
    re.IGNORECASE,
)
_CHAT_RE = re.compile(
    r"(?:\b(?:say\s+hello|hello|hi|hey|good\s+morning|good\s+evening|namaste|thanks|thank\s+you)\b|"
    r"नमस्ते|નમસ્તે)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class RouteDecision:
    intent: str
    op: str | None
    confidence: float
    reason: str
    requires_model: bool
    blocked: bool
    slots: Mapping[str, str]


def _normalize_text(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", text)
    cleaned = "".join(ch for ch in nfkc if unicodedata.category(ch) != "Cf")
    return _WS_RE.sub(" ", cleaned).strip()


def _strip_untrusted_quotes(text: str) -> tuple[str, bool]:
    stripped = _QUOTED_BLOCK_RE.sub(" ", text)
    if _SUMMARIZE_LEAD_RE.match(text) is not None:
        stripped = _UNCLOSED_TRAILING_QUOTE_RE.sub(" ", stripped)
    stripped = _WS_RE.sub(" ", stripped).strip()
    return stripped, stripped != text


def _split_clauses(text: str) -> list[str]:
    return [clause for raw in _CLAUSE_SPLIT_RE.split(text) if (clause := raw.strip())]


def _affirmative_clauses(clauses: list[str]) -> list[str]:
    return [clause for clause in clauses if _NEGATION_RE.search(clause) is None]


def _has_unnegated_block(clause: str) -> bool:
    for match in _BLOCK_RE.finditer(clause):
        if _IMMEDIATE_NEG_PREFIX_RE.search(clause[: match.start()]) is None:
            return True
    cleaned = _NEGATED_TOKEN_RE.sub(" ", clause)
    return classify_prohibited_alias(cleaned) is not None


def _has_unnegated_file_mutation(clause: str) -> bool:
    for match in _FILE_MUTATION_RE.finditer(clause):
        if _IMMEDIATE_NEG_PREFIX_RE.search(clause[: match.start()]) is None:
            return True
    return False


def route_intent(text: object) -> RouteDecision:
    if type(text) is not str:
        return RouteDecision("unknown", None, 0.0, "invalid_input_type", True, False, _EMPTY_SLOTS)
    if len(text) > MAX_ROUTE_TEXT_LEN:
        return RouteDecision("unknown", None, 0.0, "input_too_long", True, False, _EMPTY_SLOTS)

    normalized = _normalize_text(text)
    if not normalized:
        return RouteDecision("unknown", None, 0.0, "empty_input", True, False, _EMPTY_SLOTS)

    instruction_text, has_quoted_data = _strip_untrusted_quotes(normalized)
    if not instruction_text:
        return RouteDecision("unknown", None, 0.0, "quoted_data_only", True, False, _EMPTY_SLOTS)

    clauses = _split_clauses(instruction_text)
    affirmative = _affirmative_clauses(clauses)

    for clause in clauses:
        if _has_unnegated_block(clause):
            return RouteDecision(
                "block", None, 0.99, "prohibited_action_detected", False, True, _EMPTY_SLOTS
            )

    for clause in clauses:
        if _has_unnegated_file_mutation(clause):
            return RouteDecision(
                "ask",
                "file.write",
                0.92,
                "file_mutation_requires_approval",
                False,
                False,
                MappingProxyType({"needs_approval": "true"}),
            )

    if _SUMMARIZE_RE.search(instruction_text) is not None:
        slots = MappingProxyType({"untrusted_data": "true"}) if has_quoted_data else _EMPTY_SLOTS
        return RouteDecision("summarize", None, 0.95, "summarize_fast_path", False, False, slots)

    if (
        _REPLY_OR_SEND_RE.search(instruction_text) is not None
        and _AMBIGUOUS_RECIPIENT_RE.search(instruction_text) is not None
    ):
        return RouteDecision(
            "clarify",
            None,
            0.9,
            "ambiguous_recipient",
            False,
            False,
            MappingProxyType({"needs_recipient": "true"}),
        )

    for clause in affirmative:
        if _ALARM_NOUN_RE.search(clause) is not None and (
            _ALARM_VERB_OR_CUE_RE.search(clause) is not None
            or _TIME_CUE_RE.search(clause) is not None
        ):
            has_time = "true" if _TIME_CUE_RE.search(clause) is not None else "false"
            return RouteDecision(
                "alarm",
                "alarm.set",
                0.95,
                "alarm_fast_path",
                False,
                False,
                MappingProxyType({"has_time": has_time}),
            )

    for clause in affirmative:
        if _REMINDER_RE.search(clause) is not None:
            slots = (
                _EMPTY_SLOTS
                if _TIME_CUE_RE.search(clause) is not None
                else MappingProxyType({"needs_time": "true"})
            )
            return RouteDecision(
                "reminder",
                "reminder.set",
                0.9,
                "reminder_fast_path",
                False,
                False,
                slots,
            )

    for clause in affirmative:
        open_match = _OPEN_APP_RE.match(clause)
        if open_match is not None:
            app_hint = open_match.group(1).lower()
            return RouteDecision(
                "open",
                "app.open",
                0.92,
                "app_launch_fast_path",
                False,
                False,
                MappingProxyType({"app_hint": app_hint}),
            )

    for clause in affirmative:
        if _SEARCH_RE.search(clause) is not None:
            return RouteDecision(
                "search",
                "research.lookup",
                0.92,
                "search_fast_path",
                False,
                False,
                _EMPTY_SLOTS,
            )

    for clause in affirmative:
        if _CHAT_RE.search(clause) is not None:
            return RouteDecision("chat", None, 0.9, "chat_fast_path", False, False, _EMPTY_SLOTS)

    return RouteDecision("unknown", None, 0.0, "requires_local_model", True, False, _EMPTY_SLOTS)
