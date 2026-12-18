"""Report renderers and the format registry."""

from __future__ import annotations

from collections.abc import Callable

from locale_diff_check.models import AnalysisResult
from locale_diff_check.reporters import github, json_report, markdown, sarif, text

Renderer = Callable[[AnalysisResult], str]

FORMATTERS: dict[str, Renderer] = {
    "text": text.render,
    "json": json_report.render,
    "markdown": markdown.render,
    "sarif": sarif.render,
    "github": github.render,
}
FORMATS: tuple[str, ...] = tuple(FORMATTERS)


def render(report_format: str, result: AnalysisResult) -> str:
    """Render *result* in one of the registered formats."""

    return FORMATTERS[report_format](result)
