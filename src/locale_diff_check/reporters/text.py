"""Human-readable terminal report."""

from __future__ import annotations

from locale_diff_check.models import AnalysisResult, Diagnostic


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def render(result: AnalysisResult) -> str:
    lines: list[str] = [
        f"locale-diff-check {result.version} - localization QA for JSON catalogs",
        "",
        f"SOURCE  {result.source_file} ({result.source_locale}): {result.source_key_count} keys",
    ]
    for target in result.targets:
        lines.append(f"TARGET  {target.file} ({target.locale})")
    lines.append("")

    groups: dict[str, list[Diagnostic]] = {}
    for diagnostic in result.active:
        groups.setdefault(diagnostic.issue.file, []).append(diagnostic)

    for file, diagnostics in groups.items():
        lines.append(f"{file} ({diagnostics[0].issue.locale})")
        for diagnostic in diagnostics:
            issue = diagnostic.issue
            pointer = issue.pointer or "/"
            lines.append(
                f"  {diagnostic.severity.upper():<7} {issue.rule:<15} {pointer}  {issue.message}"
                + (f" (line {issue.line}, column {issue.column})" if issue.line is not None else "")
            )
        lines.append("")

    summary = (
        f"Summary: {_plural(result.errors, 'error')}, {_plural(result.warnings, 'warning')}, "
        f"{result.ignored_count} ignored, {result.baselined_count} baselined."
    )
    lines.append(summary)
    if result.baseline_stale:
        lines.append(
            f"Baseline: {result.baseline_stale} stale entr"
            + ("y is" if result.baseline_stale == 1 else "ies are")
            + " no longer reported; run --update-baseline to refresh."
        )
    if not result.active:
        lines.append("PASS: no active issues.")
    elif result.passed:
        lines.append(f"PASS: active issues do not reach the '{result.fail_on}' failure threshold.")
    else:
        lines.append(f"FAIL: active issues meet the '{result.fail_on}' failure threshold.")
    return "\n".join(lines) + "\n"
