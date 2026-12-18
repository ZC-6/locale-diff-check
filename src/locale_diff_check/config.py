"""Configuration discovery, parsing and catalog path resolution."""

from __future__ import annotations

import glob
import os
import re
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from locale_diff_check.models import IgnoreRule, Settings
from locale_diff_check.rules import (
    DEFAULT_KEY_PATTERN,
    DEFAULT_RULES,
    FAIL_ON_VALUES,
    RULE_IDS,
    RULES_BY_ID,
    SEVERITIES,
)

CONFIG_NAMES: tuple[str, ...] = ("locale-diff-check.toml", ".locale-diff-check.toml")

_TOP_LEVEL_KEYS = frozenset(
    {
        "schema",
        "source",
        "targets",
        "exclude",
        "rules",
        "ignore",
        "baseline",
        "key_pattern",
        "fail_on",
    }
)
_IGNORE_KEYS = frozenset({"rule", "locale", "key", "file", "reason"})


class ConfigError(ValueError):
    """Raised for invalid configuration, invalid CLI values or unmatched catalogs."""


def find_config(start: Path) -> Path | None:
    """Return the nearest configuration file at or above *start*, if any."""

    directory = start.resolve()
    if directory.is_file():
        directory = directory.parent
    for candidate_dir in (directory, *directory.parents):
        for name in CONFIG_NAMES:
            candidate = candidate_dir / name
            if candidate.is_file():
                return candidate
    return None


def _resolve(base: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def _string_list(data: dict[str, Any], key: str, *, required: bool) -> list[str]:
    if key not in data:
        if required:
            raise ConfigError(f"Missing required configuration key '{key}'.")
        return []
    value = data[key]
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ConfigError(f"'{key}' must be an array of non-empty strings.")
    return list(value)


def _glob_files(base: Path, patterns: Sequence[str]) -> set[Path]:
    matches: set[Path] = set()
    for pattern in patterns:
        expanded = os.path.join(str(base), os.path.expanduser(pattern))
        for found in glob.glob(expanded, recursive=True):
            path = Path(found)
            if path.is_file():
                matches.add(path.resolve())
    return matches


def resolve_catalog_args(
    source_arg: str, target_args: Sequence[str], cwd: Path
) -> tuple[Path, tuple[Path, ...]]:
    """Resolve positional CLI catalogs (targets may be glob patterns)."""

    if not target_args:
        raise ConfigError(
            "Ad-hoc mode needs a source catalog and at least one target: "
            "locale-diff-check SOURCE TARGET [TARGET ...]"
        )
    source = _resolve(cwd, source_arg)
    if not source.is_file():
        raise ConfigError(f"Source catalog not found: {source_arg}")
    targets = _glob_files(cwd, target_args)
    targets.discard(source)
    if not targets:
        raise ConfigError(
            "No target catalogs matched " + ", ".join(repr(item) for item in target_args) + "."
        )
    return source, tuple(sorted(targets, key=lambda p: p.as_posix().lower()))


def _parse_ignore(raw: Any) -> IgnoreRule:
    if not isinstance(raw, dict):
        raise ConfigError("Each [[ignore]] entry must be a table.")
    unknown = sorted(set(raw) - _IGNORE_KEYS)
    if unknown:
        raise ConfigError(
            "Unknown key(s) in [[ignore]]: "
            + ", ".join(unknown)
            + ". Allowed keys: rule, locale, key, file, reason."
        )
    values: dict[str, str | None] = {}
    for field in ("rule", "locale", "key", "file"):
        value = raw.get(field)
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ConfigError(f"[[ignore]].{field} must be a non-empty string when present.")
            values[field] = value
        else:
            values[field] = None
    if not any(values[field] is not None for field in ("rule", "locale", "key", "file")):
        raise ConfigError(
            "An [[ignore]] entry must specify at least one of rule, locale, key or file."
        )
    if values["rule"] is not None and values["rule"] not in RULES_BY_ID:
        raise ConfigError(
            f"[[ignore]].rule references unknown rule '{values['rule']}'. "
            f"Valid rules: {', '.join(RULE_IDS)}."
        )
    reason = raw.get("reason", "")
    if not isinstance(reason, str):
        raise ConfigError("[[ignore]].reason must be a string.")
    return IgnoreRule(
        rule=values["rule"],
        locale=values["locale"],
        key=values["key"],
        file=values["file"],
        reason=reason,
    )


def load_settings(config_path: Path) -> Settings:
    """Load and validate a TOML configuration file."""

    config_path = config_path.expanduser().resolve()
    if not config_path.is_file():
        raise ConfigError(f"Configuration file not found: {config_path}")
    try:
        text = config_path.read_text(encoding="utf-8-sig")
        data = tomllib.loads(text)
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"Cannot read configuration {config_path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Cannot parse configuration {config_path}: {exc}") from exc

    unknown = sorted(set(data) - _TOP_LEVEL_KEYS)
    if unknown:
        raise ConfigError(
            f"Unknown configuration key(s) in {config_path.name}: {', '.join(unknown)}. "
            f"Allowed keys: {', '.join(sorted(_TOP_LEVEL_KEYS))}."
        )

    schema = data.get("schema", 1)
    if isinstance(schema, bool) or not isinstance(schema, int):
        raise ConfigError("'schema' must be the integer 1.")
    if schema != 1:
        raise ConfigError(
            f"Unsupported configuration schema {schema}; this version supports schema 1."
        )

    base = config_path.parent
    if "source" not in data:
        raise ConfigError("Missing required configuration key 'source'.")
    source_raw = data["source"]
    if not isinstance(source_raw, str) or not source_raw.strip():
        raise ConfigError("'source' must be a non-empty path string.")
    source = _resolve(base, source_raw)
    if not source.is_file():
        raise ConfigError(f"Source catalog not found: {source_raw} (resolved to {source})")

    if "targets" not in data:
        raise ConfigError("Missing required configuration key 'targets'.")
    target_patterns = _string_list(data, "targets", required=True)
    if not target_patterns:
        raise ConfigError("'targets' must contain at least one path or glob pattern.")
    excludes = _string_list(data, "exclude", required=False)
    excluded = _glob_files(base, excludes)
    targets = _glob_files(base, target_patterns) - excluded
    targets.discard(source)
    if not targets:
        raise ConfigError(
            "No target catalogs matched 'targets' = "
            + repr(target_patterns)
            + ". Check the patterns and 'exclude' rules."
        )

    rules = dict(DEFAULT_RULES)
    raw_rules = data.get("rules", {})
    if not isinstance(raw_rules, dict):
        raise ConfigError("'rules' must be a TOML table mapping rule names to severities.")
    for name, level in raw_rules.items():
        if name not in RULES_BY_ID:
            raise ConfigError(
                f"Unknown rule '{name}' in [rules]. Valid rules: {', '.join(RULE_IDS)}."
            )
        if not isinstance(level, str) or level not in SEVERITIES:
            raise ConfigError(
                f"Invalid severity for rule '{name}': {level!r}. "
                "Expected 'error', 'warning' or 'off'."
            )
        rules[name] = level

    raw_ignore = data.get("ignore", [])
    if not isinstance(raw_ignore, list):
        raise ConfigError("'ignore' must be an array of [[ignore]] tables.")
    ignores = tuple(_parse_ignore(item) for item in raw_ignore)

    baseline: Path | None = None
    if "baseline" in data:
        raw_baseline = data["baseline"]
        if not isinstance(raw_baseline, str) or not raw_baseline.strip():
            raise ConfigError("'baseline' must be a non-empty path string.")
        baseline = _resolve(base, raw_baseline)

    key_pattern = data.get("key_pattern", DEFAULT_KEY_PATTERN)
    if not isinstance(key_pattern, str) or not key_pattern:
        raise ConfigError("'key_pattern' must be a non-empty regular expression string.")
    try:
        re.compile(key_pattern)
    except re.error as exc:
        raise ConfigError(f"Invalid 'key_pattern' regular expression: {exc}") from exc

    fail_on = data.get("fail_on", "error")
    if not isinstance(fail_on, str) or fail_on not in FAIL_ON_VALUES:
        raise ConfigError("'fail_on' must be one of: error, warning, never.")

    return Settings(
        base_dir=base,
        report_base=base,
        source=source,
        targets=tuple(sorted(targets, key=lambda p: p.as_posix().lower())),
        rules=rules,
        ignore=ignores,
        baseline=baseline,
        key_pattern=key_pattern,
        fail_on=fail_on,
        config_path=config_path,
    )


def default_settings(cwd: Path) -> Settings:
    """Settings used as the starting point for ad-hoc CLI runs."""

    cwd = cwd.resolve()
    return Settings(
        base_dir=cwd,
        report_base=cwd,
        source=cwd,
        targets=(),
        rules=dict(DEFAULT_RULES),
        config_path=None,
    )
