"""Command-line interface for locale-diff-check.

Exit codes
----------
0   analysis passed (including ``--fail-on never`` and baseline updates)
1   analysis found issues reaching the configured failure threshold, or the
    source catalog could not be loaded
2   invalid command line, configuration, baseline, or output path
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from locale_diff_check import __version__
from locale_diff_check.analyzer import AnalysisError, analyze
from locale_diff_check.baseline import Baseline, BaselineError, load_baseline
from locale_diff_check.config import (
    ConfigError,
    default_settings,
    find_config,
    load_settings,
    resolve_catalog_args,
)
from locale_diff_check.models import Settings
from locale_diff_check.reporters import FORMATS, render
from locale_diff_check.rules import (
    FAIL_ON_VALUES,
    RULES,
    RULES_BY_ID,
    SEVERITIES,
)

EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2

_EPILOG = """\
examples:
  locale-diff-check locales/en.json locales/fr.json locales/de.json
  locale-diff-check locales/en.json "locales/*.json"
  locale-diff-check --config examples/demo/locale-diff-check.toml
  locale-diff-check --source locales/en.json --target locales/fr.json
  locale-diff-check --config demo.toml --target locales/fr.json --format markdown
  locale-diff-check --rule icu=warning --rule untranslated=warning
  locale-diff-check --config demo.toml --baseline locale-baseline.json --update-baseline
  locale-diff-check --list-rules

exit codes: 0 = passed, 1 = lint findings (or unreadable source), 2 = usage/configuration error.

Target locale codes are derived from each target file's stem, e.g. ``zh-CN.json``
is reported as locale ``zh-CN``. Use one file per locale. The source locale is
derived from the source file's stem.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="locale-diff-check",
        description=(
            "Offline localization QA for JSON catalogs: parity, placeholders, "
            "ICU MessageFormat arguments, HTML markup, whitespace, untranslated copy, "
            "ignores and baselines. Zero runtime dependencies."
        ),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "catalogs",
        nargs="*",
        metavar="CATALOG",
        help=(
            "source catalog followed by target catalogs or glob patterns. "
            "When --source is supplied every positional argument is a target."
        ),
    )
    parser.add_argument(
        "--source",
        dest="source_option",
        metavar="PATH",
        help="source catalog; overrides the configuration source and makes positionals targets",
    )
    parser.add_argument(
        "--config",
        type=Path,
        metavar="PATH",
        help=(
            "path to locale-diff-check.toml or .locale-diff-check.toml. "
            "Without this option the nearest configuration above the current directory is used"
        ),
    )
    parser.add_argument(
        "--target",
        dest="target_options",
        action="append",
        default=None,
        metavar="PATH",
        help="target catalog or glob pattern, repeatable; combines with positional targets and replaces configured targets",
    )
    parser.add_argument(
        "--format",
        dest="report_format",
        choices=FORMATS,
        default="text",
        help="report format (default: text). 'github' prints workflow commands; 'sarif' is SARIF 2.1.0",
    )
    parser.add_argument(
        "--output",
        "-o",
        metavar="PATH",
        help="write the report to PATH instead of stdout ('-' means stdout)",
    )
    parser.add_argument(
        "--fail-on",
        choices=FAIL_ON_VALUES,
        help="failure threshold: error (default), warning, or never",
    )
    parser.add_argument(
        "--rule",
        action="append",
        default=None,
        metavar="RULE=SEVERITY",
        help="override a rule's severity (error|warning|off); repeatable",
    )
    parser.add_argument(
        "--key-pattern",
        metavar="REGEX",
        help="regular expression every dotted source key must match when key-convention is enabled",
    )
    parser.add_argument(
        "--baseline",
        metavar="PATH",
        help="baseline JSON file to suppress known findings; overrides the configured path",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="record the remaining non-ignored findings in the baseline and pass",
    )
    parser.add_argument(
        "--list-rules",
        action="store_true",
        help="list the rules, their default severities and summaries, then exit",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def rules_table() -> str:
    """Return an aligned table describing every rule."""

    rows = [(rule.id, rule.default, rule.summary) for rule in RULES]
    headers = ("RULE", "DEFAULT", "SUMMARY")
    id_width = max(len(headers[0]), *(len(row[0]) for row in rows))
    level_width = max(len(headers[1]), *(len(row[1]) for row in rows))
    lines = [
        f"{headers[0]:<{id_width}}  {headers[1]:<{level_width}}  {headers[2]}",
        f"{'-' * id_width}  {'-' * level_width}  {'-' * max(len(headers[2]), *(len(r[2]) for r in rows))}",
    ]
    lines.extend(
        f"{name:<{id_width}}  {level:<{level_width}}  {summary}" for name, level, summary in rows
    )
    return "\n".join(lines) + "\n"


def _resolve_cli_path(value: str, cwd: Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = cwd / path
    return path.resolve()


def _apply_rule_overrides(settings: Settings, overrides: Sequence[str] | None) -> Settings:
    if not overrides:
        return settings
    rules = dict(settings.rules)
    for raw in overrides:
        name, separator, level = raw.partition("=")
        name = name.strip()
        level = level.strip()
        if not separator or not name or not level:
            raise ConfigError(f"Invalid --rule value {raw!r}; expected RULE=SEVERITY.")
        if name not in RULES_BY_ID:
            raise ConfigError(
                f"--rule references unknown rule '{name}'. Valid rules: {', '.join(RULES_BY_ID)}."
            )
        if level not in SEVERITIES:
            raise ConfigError(
                f"Invalid severity for rule '{name}': {level!r}. "
                "Expected 'error', 'warning' or 'off'."
            )
        rules[name] = level
    return replace(settings, rules=rules)


def _build_settings(args: argparse.Namespace, cwd: Path) -> Settings:
    """Merge configuration-file settings with command-line overrides."""

    if args.config is not None:
        settings = load_settings(_resolve_cli_path(str(args.config), cwd))
    else:
        discovered = find_config(cwd)
        settings = load_settings(discovered) if discovered is not None else default_settings(cwd)

    positionals = list(args.catalogs)
    target_options = list(args.target_options or [])

    if args.source_option is not None:
        source_cli: str | None = args.source_option
        target_cli = [*positionals, *target_options]
    elif positionals:
        source_cli = positionals[0]
        target_cli = [*positionals[1:], *target_options]
    else:
        source_cli = None
        target_cli = target_options

    if source_cli is not None and target_cli:
        source, targets = resolve_catalog_args(source_cli, target_cli, cwd)
        settings = replace(settings, source=source, targets=targets)
    elif source_cli is not None:
        source = _resolve_cli_path(source_cli, cwd)
        if not source.is_file():
            raise ConfigError(f"Source catalog not found: {source_cli}")
        if not settings.targets:
            raise ConfigError(
                "Ad-hoc mode needs a source catalog and at least one target: "
                "locale-diff-check SOURCE TARGET [TARGET ...]"
            )
        settings = replace(
            settings,
            source=source,
            targets=tuple(path for path in settings.targets if path != source),
        )
    elif target_cli:
        if not settings.config_path:
            raise ConfigError(
                "No source catalog. Provide SOURCE TARGET [TARGET ...] or --source with targets."
            )
        _, targets = resolve_catalog_args(settings.source.as_posix(), target_cli, cwd)
        settings = replace(settings, targets=targets)

    if not settings.targets:
        raise ConfigError(
            "No target catalogs. Provide TARGET arguments, repeat --target, or configure 'targets'."
        )

    settings = _apply_rule_overrides(settings, args.rule)
    if args.fail_on is not None:
        settings = replace(settings, fail_on=args.fail_on)
    if args.key_pattern is not None:
        try:
            re.compile(args.key_pattern)
        except re.error as exc:
            raise ConfigError(f"Invalid --key-pattern regular expression: {exc}") from exc
        settings = replace(settings, key_pattern=args.key_pattern)
    if args.baseline is not None:
        settings = replace(settings, baseline=_resolve_cli_path(args.baseline, cwd))
    if args.update_baseline and settings.baseline is None:
        raise ConfigError(
            "--update-baseline requires a baseline path via --baseline PATH or the "
            "'baseline' configuration key."
        )
    return settings


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.list_rules:
        sys.stdout.write(rules_table())
        return EXIT_OK

    cwd = Path.cwd()
    try:
        settings = _build_settings(args, cwd)
        baseline: Baseline | None = None
        if settings.baseline is not None and not args.update_baseline:
            try:
                baseline = load_baseline(settings.baseline)
            except BaselineError as exc:
                raise ConfigError(str(exc)) from exc
        try:
            result = analyze(
                settings,
                version=__version__,
                baseline=baseline,
                update_baseline=args.update_baseline,
            )
        except BaselineError as exc:
            raise ConfigError(str(exc)) from exc
    except ConfigError as exc:
        parser.exit(EXIT_USAGE, f"{parser.prog}: error: {exc}\n")
    except (AnalysisError, OSError) as exc:
        print(f"{parser.prog}: error: {exc}", file=sys.stderr)
        return EXIT_ISSUES

    try:
        output = render(args.report_format, result)
        if args.output is not None and args.output != "-":
            output_path = Path(args.output).expanduser()
            if not output_path.is_absolute():
                output_path = cwd / output_path
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(output, encoding="utf-8", newline="\n")
        else:
            sys.stdout.write(output)
    except OSError as exc:
        print(f"{parser.prog}: error: cannot write report: {exc}", file=sys.stderr)
        return EXIT_USAGE

    if args.update_baseline:
        print(
            f"{parser.prog}: updated baseline {settings.baseline} "
            f"with {result.baselined_count} issue(s).",
            file=sys.stderr,
        )
    return EXIT_OK if result.passed else EXIT_ISSUES


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
