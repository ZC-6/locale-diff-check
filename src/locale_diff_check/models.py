"""Shared immutable data structures."""

from __future__ import annotations

import fnmatch
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from locale_diff_check.rules import DEFAULT_KEY_PATTERN, DEFAULT_RULES


@dataclass(frozen=True, slots=True)
class Issue:
    """A single finding, independent of the severity configured for its rule."""

    rule: str
    locale: str
    file: str
    pointer: str = ""
    key: str = ""
    message: str = ""
    line: int | None = None
    column: int | None = None

    def fingerprint(self) -> str:
        """Stable identifier used by baseline files.

        It intentionally covers the rule, locale, file, pointer, message and
        source position. Counts, severities and ignore configuration do not
        affect it, so raising or lowering a rule's severity keeps a baseline
        entry valid.
        """

        parts = (
            "locale-diff-check/baseline/v1",
            self.rule,
            self.locale,
            self.file,
            self.pointer,
            self.message,
            str(self.line or 0),
            str(self.column or 0),
        )
        return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class IgnoreRule:
    """A scoped suppression from an ``[[ignore]]`` table."""

    rule: str | None = None
    locale: str | None = None
    key: str | None = None
    file: str | None = None
    reason: str = ""

    def matches(self, issue: Issue) -> bool:
        """Return True when every specified field matches the issue."""

        if self.rule is not None and self.rule != issue.rule:
            return False
        checks = (
            (self.locale, issue.locale),
            (self.key, issue.key),
            (self.file, issue.file),
        )
        for pattern, value in checks:
            if pattern is not None and not fnmatch.fnmatchcase(value, pattern):
                return False
        return True


@dataclass(frozen=True, slots=True)
class Settings:
    """Resolved analysis settings."""

    base_dir: Path
    report_base: Path
    source: Path
    targets: tuple[Path, ...]
    rules: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_RULES))
    ignore: tuple[IgnoreRule, ...] = ()
    baseline: Path | None = None
    key_pattern: str = DEFAULT_KEY_PATTERN
    fail_on: str = "error"
    config_path: Path | None = None


@dataclass(frozen=True, slots=True)
class TargetInfo:
    """Per-target statistics shown by the reporters."""

    locale: str
    file: str
    key_count: int


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """An active issue together with the severity that applies to it."""

    issue: Issue
    severity: str


@dataclass(slots=True)
class AnalysisResult:
    """Everything reporters need, after ignore and baseline filtering."""

    version: str
    source_locale: str
    source_file: str
    source_key_count: int
    targets: list[TargetInfo]
    active: list[Diagnostic]
    ignored_count: int
    baselined_count: int
    baseline_stale: int
    fail_on: str
    rule_levels: dict[str, str]

    @property
    def errors(self) -> int:
        return sum(1 for item in self.active if item.severity == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for item in self.active if item.severity == "warning")

    @property
    def passed(self) -> bool:
        """Whether the active issues satisfy the configured failure threshold."""

        if self.fail_on == "never":
            return True
        if self.fail_on == "warning":
            return self.errors == 0 and self.warnings == 0
        return self.errors == 0
