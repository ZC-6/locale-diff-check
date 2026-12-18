"""Stable machine-readable JSON report (schemaVersion 1)."""

from __future__ import annotations

import json

from locale_diff_check import PROJECT_URL
from locale_diff_check.models import AnalysisResult


def to_dict(result: AnalysisResult) -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "tool": {
            "name": "locale-diff-check",
            "version": result.version,
            "informationUri": PROJECT_URL,
        },
        "summary": {
            "errors": result.errors,
            "warnings": result.warnings,
            "ignored": result.ignored_count,
            "baselined": result.baselined_count,
            "baselineStale": result.baseline_stale,
            "failOn": result.fail_on,
            "passed": result.passed,
            "sourceLocale": result.source_locale,
            "sourceFile": result.source_file,
            "sourceKeys": result.source_key_count,
            "targets": len(result.targets),
        },
        "targets": [
            {"locale": target.locale, "file": target.file, "keys": target.key_count}
            for target in result.targets
        ],
        "issues": [
            {
                "rule": diagnostic.issue.rule,
                "severity": diagnostic.severity,
                "locale": diagnostic.issue.locale,
                "file": diagnostic.issue.file,
                "key": diagnostic.issue.key,
                "pointer": diagnostic.issue.pointer,
                "message": diagnostic.issue.message,
                "line": diagnostic.issue.line,
                "column": diagnostic.issue.column,
                "fingerprint": diagnostic.issue.fingerprint(),
            }
            for diagnostic in result.active
        ],
    }


def render(result: AnalysisResult) -> str:
    return json.dumps(to_dict(result), ensure_ascii=False, indent=2) + "\n"
