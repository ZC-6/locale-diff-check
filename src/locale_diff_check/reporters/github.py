"""GitHub Actions workflow commands (annotations)."""

from __future__ import annotations

from locale_diff_check.models import AnalysisResult


def _escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(text: str) -> str:
    return _escape_data(text).replace(":", "%3A").replace(",", "%2C")


def render(result: AnalysisResult) -> str:
    lines: list[str] = []
    for diagnostic in result.active:
        issue = diagnostic.issue
        command = "error" if diagnostic.severity == "error" else "warning"
        properties = [f"file={_escape_property(issue.file)}"]
        if issue.line is not None:
            properties.append(f"line={issue.line}")
            if issue.column is not None:
                properties.append(f"col={issue.column}")
        title = f"locale-diff-check: {issue.rule} ({issue.locale})"
        properties.append(f"title={_escape_property(title)}")
        location = issue.pointer or issue.key or "/"
        message = f"[{issue.locale}] {location}: {issue.message}"
        lines.append(f"::{command} {','.join(properties)}::{_escape_data(message)}")
    if not lines:
        return ""
    return "\n".join(lines) + "\n"
