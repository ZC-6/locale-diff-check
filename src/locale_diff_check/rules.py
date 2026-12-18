"""The rule registry: one place that defines every diagnostic the tool can emit."""

from __future__ import annotations

from dataclasses import dataclass

SEVERITIES = ("error", "warning", "off")
SEVERITY_RANK = {"off": 0, "warning": 1, "error": 2}
FAIL_ON_VALUES = ("error", "warning", "never")


@dataclass(frozen=True, slots=True)
class Rule:
    """Metadata for a single diagnostic rule."""

    id: str
    default: str
    summary: str


RULES: tuple[Rule, ...] = (
    Rule(
        "missing",
        "error",
        "A key from the source catalog is absent from a target catalog.",
    ),
    Rule(
        "extra",
        "warning",
        "A target catalog contains a key that is not present in the source catalog.",
    ),
    Rule(
        "empty",
        "error",
        "A target translation is an empty or whitespace-only string.",
    ),
    Rule(
        "placeholder",
        "error",
        "Interpolation placeholders (single braces, double braces or printf) differ from the source.",
    ),
    Rule(
        "icu",
        "error",
        "ICU MessageFormat syntax is invalid or ICU arguments differ from the source.",
    ),
    Rule(
        "html",
        "warning",
        "HTML tags or attribute names differ from the source string.",
    ),
    Rule(
        "whitespace",
        "warning",
        "Leading or trailing whitespace differs from the source string.",
    ),
    Rule(
        "untranslated",
        "off",
        "The target value is identical to the source value (possible untranslated string).",
    ),
    Rule(
        "key-convention",
        "off",
        "A source key does not match the configured key_pattern regular expression.",
    ),
    Rule(
        "parse-error",
        "error",
        "A catalog could not be read or parsed as JSON.",
    ),
    Rule(
        "duplicate-key",
        "error",
        "A JSON object contains the same key more than once.",
    ),
    Rule(
        "invalid-value",
        "error",
        "A catalog value is not a translation string or a catalog root is not a JSON object.",
    ),
)

RULES_BY_ID: dict[str, Rule] = {rule.id: rule for rule in RULES}
DEFAULT_RULES: dict[str, str] = {rule.id: rule.default for rule in RULES}
RULE_IDS: tuple[str, ...] = tuple(rule.id for rule in RULES)

DEFAULT_KEY_PATTERN = r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$"
