"""Small helpers shared by the test modules."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from locale_diff_check import __version__
from locale_diff_check.analyzer import analyze
from locale_diff_check.baseline import Baseline
from locale_diff_check.config import default_settings
from locale_diff_check.models import AnalysisResult, Diagnostic, IgnoreRule, Settings
from locale_diff_check.rules import DEFAULT_RULES


def write_json(path: Path, data: Any) -> Path:
    """Write JSON as UTF-8 with a trailing newline and return the path."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return path


def make_settings(
    base: Path,
    source: Path,
    targets: Sequence[Path],
    *,
    rules: Mapping[str, str] | None = None,
    ignore: Iterable[IgnoreRule] = (),
    **overrides: Any,
) -> Settings:
    """Build ad-hoc settings rooted at *base* with optional overrides."""

    resolved_rules = dict(DEFAULT_RULES)
    if rules:
        resolved_rules.update(rules)
    settings = replace(
        default_settings(base),
        source=source,
        targets=tuple(targets),
        rules=resolved_rules,
        ignore=tuple(ignore),
    )
    if overrides:
        settings = replace(settings, **overrides)
    return settings


def run_analysis(
    tmp_path: Path,
    source: dict[str, Any],
    target: dict[str, Any],
    *,
    locale: str = "fr",
    target_name: str | None = None,
    rules: Mapping[str, str] | None = None,
    ignore: Iterable[IgnoreRule] = (),
    fail_on: str = "error",
    key_pattern: str | None = None,
    baseline: Baseline | None = None,
    update_baseline: bool = False,
    baseline_path: Path | None = None,
) -> AnalysisResult:
    """Analyze one source/target pair and return the result."""

    source_path = write_json(tmp_path / "en.json", source)
    target_path = write_json(tmp_path / (target_name or f"{locale}.json"), target)
    settings = make_settings(
        tmp_path,
        source_path,
        [target_path],
        rules=rules,
        ignore=ignore,
        fail_on=fail_on,
        baseline=baseline_path,
    )
    if key_pattern is not None:
        settings = replace(settings, key_pattern=key_pattern)
    return analyze(
        settings,
        version=__version__,
        baseline=baseline,
        update_baseline=update_baseline,
    )


def issues_for(result: AnalysisResult, rule: str | None = None) -> list[Diagnostic]:
    """Return active diagnostics, optionally restricted to one rule."""

    if rule is None:
        return list(result.active)
    return [item for item in result.active if item.issue.rule == rule]


def issue_rules(result: AnalysisResult) -> list[str]:
    return [item.issue.rule for item in result.active]


def issue_keys(result: AnalysisResult, rule: str | None = None) -> list[str]:
    return [item.issue.key for item in issues_for(result, rule)]


def messages(result: AnalysisResult, rule: str) -> list[str]:
    return [item.issue.message for item in issues_for(result, rule)]
