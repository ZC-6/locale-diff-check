"""SARIF 2.1.0 output for GitHub code scanning and other SARIF consumers."""

from __future__ import annotations

import json
from urllib.parse import quote

from locale_diff_check import PROJECT_URL
from locale_diff_check.models import AnalysisResult
from locale_diff_check.rules import RULES


def _sarif_level(severity: str) -> str:
    if severity == "error":
        return "error"
    if severity == "warning":
        return "warning"
    return "none"


def _location(diagnostic: object) -> dict[str, object]:
    issue = diagnostic.issue  # type: ignore[attr-defined]
    start_line = issue.line if issue.line is not None else 1
    start_column = issue.column if issue.column is not None else 1
    return {
        "physicalLocation": {
            "artifactLocation": {"uri": quote(issue.file, safe="/")},
            "region": {"startLine": start_line, "startColumn": start_column},
        }
    }


def to_dict(result: AnalysisResult) -> dict[str, object]:
    rule_index = {rule.id: index for index, rule in enumerate(RULES)}
    rules = [
        {
            "id": rule.id,
            "shortDescription": {"text": rule.summary},
            "helpUri": f"{PROJECT_URL}/blob/main/docs/rules.md#{rule.id}",
            "defaultConfiguration": {
                "level": _sarif_level(result.rule_levels.get(rule.id, rule.default))
            },
            "properties": {"tags": ["localization", "i18n"]},
        }
        for rule in RULES
    ]
    results = []
    for diagnostic in result.active:
        issue = diagnostic.issue
        location = issue.pointer or issue.key or "/"
        entry: dict[str, object] = {
            "ruleId": issue.rule,
            "level": _sarif_level(diagnostic.severity),
            "message": {"text": f"[{issue.locale}] {location}: {issue.message}"},
            "locations": [_location(diagnostic)],
            "properties": {
                "locale": issue.locale,
                "key": issue.key,
                "pointer": issue.pointer,
                "file": issue.file,
            },
        }
        if issue.rule in rule_index:
            entry["ruleIndex"] = rule_index[issue.rule]
        results.append(entry)
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "locale-diff-check",
                        "version": result.version,
                        "semanticVersion": result.version,
                        "informationUri": PROJECT_URL,
                        "rules": rules,
                    }
                },
                "automationDetails": {"id": "locale-diff-check/"},
                "results": results,
            }
        ],
    }


def render(result: AnalysisResult) -> str:
    return json.dumps(to_dict(result), ensure_ascii=False, indent=2) + "\n"
