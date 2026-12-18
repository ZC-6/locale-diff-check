"""The analysis pipeline: compare catalogs and produce diagnostics."""

from __future__ import annotations

import os
import re
from pathlib import Path

from locale_diff_check.baseline import Baseline, apply_baseline, write_baseline
from locale_diff_check.catalog import CatalogLoadError, load_catalog
from locale_diff_check.icu import analyze_icu, compare_icu_arguments, format_problem
from locale_diff_check.markup import compare_markup
from locale_diff_check.models import AnalysisResult, Diagnostic, Issue, Settings, TargetInfo
from locale_diff_check.placeholders import compare_placeholders, extract_placeholders
from locale_diff_check.rules import DEFAULT_RULES


class AnalysisError(Exception):
    """Raised when analysis cannot start, e.g. the source catalog is unreadable."""


def display_path(path: Path, base: Path) -> str:
    """Paths in reports are POSIX-style and relative to the report base."""

    try:
        relative = os.path.relpath(path, base)
    except ValueError:
        return path.as_posix()
    return Path(relative).as_posix()


def _edge_whitespace(value: str) -> tuple[str, str]:
    leading = value[: len(value) - len(value.lstrip())]
    trailing = value[len(value.rstrip()) :]
    return leading, trailing


def _blocked_pointer(pointer: str, prefixes: tuple[str, ...]) -> bool:
    for prefix in prefixes:
        if prefix == "" or pointer == prefix or pointer.startswith(prefix + "/"):
            return True
    return False


def analyze(
    settings: Settings,
    *,
    version: str,
    baseline: Baseline | None = None,
    update_baseline: bool = False,
) -> AnalysisResult:
    """Analyze every target catalog against the source catalog."""

    rules = {
        rule_id: settings.rules.get(rule_id, default) for rule_id, default in DEFAULT_RULES.items()
    }
    raw: list[Diagnostic] = []

    def add(
        rule: str,
        locale: str,
        file: str,
        pointer: str = "",
        key: str = "",
        message: str = "",
        line: int | None = None,
        column: int | None = None,
    ) -> None:
        severity = rules.get(rule, "off")
        if severity == "off":
            return
        issue = Issue(
            rule=rule,
            locale=locale,
            file=file,
            pointer=pointer,
            key=key,
            message=message,
            line=line,
            column=column,
        )
        raw.append(Diagnostic(issue=issue, severity=severity))

    source_file = display_path(settings.source, settings.report_base)
    source_locale = settings.source.stem
    try:
        source_catalog = load_catalog(settings.source, locale=source_locale, file=source_file)
    except CatalogLoadError as exc:
        location = ""
        if exc.line is not None:
            location = f" (line {exc.line}, column {exc.column})"
        raise AnalysisError(
            f"Cannot analyze source catalog {source_file}: {exc.message}{location}"
        ) from exc

    for issue in source_catalog.issues:
        add(
            issue.rule,
            issue.locale,
            issue.file,
            issue.pointer,
            issue.key,
            issue.message,
            issue.line,
            issue.column,
        )

    if rules.get("key-convention", "off") != "off":
        pattern = re.compile(settings.key_pattern)
        for entry in source_catalog.entries.values():
            if pattern.fullmatch(entry.key) is None:
                add(
                    "key-convention",
                    source_locale,
                    source_file,
                    entry.pointer,
                    entry.key,
                    f"Key does not match the configured key_pattern {settings.key_pattern!r}.",
                )

    source_icu = {}
    for entry in source_catalog.entries.values():
        analysis = analyze_icu(entry.value)
        source_icu[entry.pointer] = analysis
        if analysis.attempted:
            for problem in analysis.errors:
                add(
                    "icu",
                    source_locale,
                    source_file,
                    entry.pointer,
                    entry.key,
                    "Invalid ICU message: " + format_problem(problem, entry.value) + ".",
                )

    source_blocked = source_catalog.invalid_prefixes
    targets: list[TargetInfo] = []

    for target_path in settings.targets:
        locale = target_path.stem
        file = display_path(target_path, settings.report_base)
        try:
            target_catalog = load_catalog(target_path, locale=locale, file=file)
        except CatalogLoadError as exc:
            add(
                exc.rule,
                locale,
                file,
                message=exc.message,
                line=exc.line,
                column=exc.column,
            )
            targets.append(TargetInfo(locale=locale, file=file, key_count=0))
            continue

        targets.append(TargetInfo(locale=locale, file=file, key_count=len(target_catalog.entries)))
        for issue in target_catalog.issues:
            add(
                issue.rule,
                issue.locale,
                issue.file,
                issue.pointer,
                issue.key,
                issue.message,
                issue.line,
                issue.column,
            )

        # An empty root or invalid root object has no usable translations. Do not
        # add one missing-key diagnostic per source key on top of that finding.
        if any(
            issue.rule == "invalid-value" and issue.pointer == "" for issue in target_catalog.issues
        ):
            continue

        for entry in source_catalog.entries.values():
            translated = target_catalog.entries.get(entry.pointer)
            if translated is None:
                add(
                    "missing",
                    locale,
                    file,
                    entry.pointer,
                    entry.key,
                    "Missing translation for a key present in the source catalog.",
                )
                continue

            if not translated.value.strip():
                add(
                    "empty",
                    locale,
                    file,
                    translated.pointer,
                    translated.key,
                    "Translation is empty or whitespace-only.",
                )
                continue

            src_icu = source_icu[entry.pointer]
            tgt_icu = analyze_icu(translated.value)
            icu_active = src_icu.attempted or tgt_icu.attempted
            if icu_active:
                for problem in tgt_icu.errors:
                    add(
                        "icu",
                        locale,
                        file,
                        translated.pointer,
                        translated.key,
                        "Invalid ICU message: " + format_problem(problem, translated.value) + ".",
                    )
                if not src_icu.errors and not tgt_icu.errors:
                    icu_message = compare_icu_arguments(src_icu, tgt_icu)
                    if icu_message:
                        add(
                            "icu",
                            locale,
                            file,
                            translated.pointer,
                            translated.key,
                            icu_message,
                        )

            include_single = not icu_active
            src_tokens = extract_placeholders(entry.value, include_single=include_single)
            tgt_tokens = extract_placeholders(translated.value, include_single=include_single)
            placeholder_message = compare_placeholders(src_tokens, tgt_tokens)
            if placeholder_message:
                add(
                    "placeholder",
                    locale,
                    file,
                    translated.pointer,
                    translated.key,
                    placeholder_message,
                )

            markup_message = compare_markup(entry.value, translated.value)
            if markup_message:
                add(
                    "html",
                    locale,
                    file,
                    translated.pointer,
                    translated.key,
                    markup_message,
                )

            if _edge_whitespace(entry.value) != _edge_whitespace(translated.value):
                add(
                    "whitespace",
                    locale,
                    file,
                    translated.pointer,
                    translated.key,
                    "Leading or trailing whitespace differs from source.",
                )

            if translated.value == entry.value:
                add(
                    "untranslated",
                    locale,
                    file,
                    translated.pointer,
                    translated.key,
                    "Translation is identical to the source value.",
                )

        for extra in target_catalog.entries.values():
            if extra.pointer in source_catalog.entries:
                continue
            if _blocked_pointer(extra.pointer, source_blocked):
                continue
            add(
                "extra",
                locale,
                file,
                extra.pointer,
                extra.key,
                "Key is not present in the source catalog.",
            )

    kept: list[Diagnostic] = []
    ignored_count = 0
    for diagnostic in raw:
        if any(rule.matches(diagnostic.issue) for rule in settings.ignore):
            ignored_count += 1
        else:
            kept.append(diagnostic)

    if update_baseline:
        if settings.baseline is None:
            raise AnalysisError(
                "--update-baseline needs a baseline path (--baseline or 'baseline' in the config)."
            )
        baselined_count = write_baseline(settings.baseline, kept)
        active: list[Diagnostic] = []
        baseline_stale = 0
    else:
        active, baselined_count, baseline_stale = apply_baseline(kept, baseline)

    return AnalysisResult(
        version=version,
        source_locale=source_locale,
        source_file=source_file,
        source_key_count=len(source_catalog.entries),
        targets=targets,
        active=active,
        ignored_count=ignored_count,
        baselined_count=baselined_count,
        baseline_stale=baseline_stale,
        fail_on=settings.fail_on,
        rule_levels=rules,
    )
