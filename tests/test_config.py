"""Tests for TOML settings loading, validation and catalog resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from locale_diff_check.config import (
    ConfigError,
    default_settings,
    find_config,
    load_settings,
    resolve_catalog_args,
)
from locale_diff_check.rules import DEFAULT_KEY_PATTERN, DEFAULT_RULES
from tests.support import write_json


def write_config(directory: Path, text: str, name: str = "locale-diff-check.toml") -> Path:
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


def minimal_config(**overrides: str) -> str:
    values = {"source": "'locales/en.json'", "targets": '["locales/fr.json"]'}
    values.update(overrides)
    lines = [f"{key} = {value}" for key, value in values.items()]
    return "\n".join(lines) + "\n"


def seed_basic(directory: Path) -> None:
    locales = directory / "locales"
    locales.mkdir(exist_ok=True)
    write_json(locales / "en.json", {"hello": "Hello"})
    write_json(locales / "fr.json", {"hello": "Bonjour"})
    write_json(locales / "de.json", {"hello": "Hallo"})
    write_json(locales / "_partial.json", {"hello": "Skip"})


def test_find_config_walks_up_from_a_directory_or_file(tmp_path: Path) -> None:
    nested = tmp_path / "a" / "b" / "c"
    nested.mkdir(parents=True)
    assert find_config(nested) is None
    config = write_config(tmp_path, "source = 'x'\n", name=".locale-diff-check.toml")
    assert find_config(nested) == config
    assert find_config(nested / "some-file.txt") == config
    preferred = write_config(tmp_path, "source = 'y'\n")
    assert find_config(nested) == preferred
    nested_config = write_config(nested, "source = 'z'\n", name="locale-diff-check.toml")
    assert find_config(nested) == nested_config


def test_load_settings_minimal_defaults_and_relative_paths(tmp_path: Path) -> None:
    seed_basic(tmp_path)
    config = write_config(tmp_path, minimal_config() + "\n[rules]\nmissing = 'warning'\n")
    settings = load_settings(config)
    assert settings.config_path == config
    assert settings.base_dir == tmp_path.resolve()
    assert settings.report_base == tmp_path.resolve()
    assert settings.source == (tmp_path / "locales" / "en.json").resolve()
    assert settings.targets == ((tmp_path / "locales" / "fr.json").resolve(),)
    assert settings.rules == {**DEFAULT_RULES, "missing": "warning"}
    assert settings.ignore == ()
    assert settings.baseline is None
    assert settings.key_pattern == DEFAULT_KEY_PATTERN
    assert settings.fail_on == "error"


def test_targets_globs_sorting_exclusions_and_source_removal(tmp_path: Path) -> None:
    seed_basic(tmp_path)
    nested = tmp_path / "locales" / "more"
    nested.mkdir()
    write_json(nested / "es.json", {"hello": "Hola"})
    config = write_config(
        tmp_path,
        "source = 'locales/en.json'\n"
        'targets = ["locales/*.json", "locales/more/*.json"]\n'
        'exclude = ["locales/_*.json", "locales/en.json"]\n',
    )
    settings = load_settings(config)
    assert [path.name for path in settings.targets] == ["de.json", "fr.json", "es.json"]
    assert settings.source not in settings.targets


def test_ignore_rules_are_parsed_with_optional_reason_and_glob_fields(tmp_path: Path) -> None:
    seed_basic(tmp_path)
    config = write_config(
        tmp_path,
        minimal_config()
        + "\n[[ignore]]\n"
        + "rule = 'missing'\nlocale = 'fr*'\nkey = 'nav.*'\nfile = 'locales/*.json'\nreason = 'tracked in I18N-7'\n"
        + "\n[[ignore]]\n"
        + "key = 'brand'\n",
    )
    settings = load_settings(config)
    assert len(settings.ignore) == 2
    first, second = settings.ignore
    assert (first.rule, first.locale, first.key, first.file, first.reason) == (
        "missing",
        "fr*",
        "nav.*",
        "locales/*.json",
        "tracked in I18N-7",
    )
    assert (second.rule, second.locale, second.key, second.file, second.reason) == (
        None,
        None,
        "brand",
        None,
        "",
    )


def test_baseline_key_pattern_and_fail_on_are_loaded(tmp_path: Path) -> None:
    seed_basic(tmp_path)
    config = write_config(
        tmp_path,
        minimal_config()
        + "baseline = 'reports/baseline.json'\n"
        + "key_pattern = '^[A-Z_]+$'\n"
        + "fail_on = 'warning'\n",
    )
    settings = load_settings(config)
    assert settings.baseline == (tmp_path / "reports" / "baseline.json").resolve()
    assert settings.key_pattern == "^[A-Z_]+$"
    assert settings.fail_on == "warning"


def test_default_settings_for_ad_hoc_runs(tmp_path: Path) -> None:
    settings = default_settings(tmp_path)
    assert settings.base_dir == tmp_path.resolve()
    assert settings.report_base == tmp_path.resolve()
    assert settings.source == tmp_path.resolve()
    assert settings.targets == ()
    assert settings.rules == DEFAULT_RULES
    assert settings.config_path is None
    assert settings.fail_on == "error"


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("schema = 2\n" + minimal_config(), "Unsupported configuration schema 2"),
        ("schema = true\n" + minimal_config(), "'schema' must be the integer 1"),
        ("schema = '1'\n" + minimal_config(), "'schema' must be the integer 1"),
        ("targets = ['locales/fr.json']\n", "Missing required configuration key 'source'"),
        ("source = 'locales/en.json'\n", "Missing required configuration key 'targets'"),
        (
            "source = ''\ntargets = ['locales/fr.json']\n",
            "'source' must be a non-empty path string",
        ),
        ("source = 1\ntargets = ['locales/fr.json']\n", "'source' must be a non-empty path string"),
        (
            "source = 'locales/nope.json'\ntargets = ['locales/fr.json']\n",
            "Source catalog not found",
        ),
        (
            minimal_config(targets="'locales/fr.json'"),
            "'targets' must be an array of non-empty strings",
        ),
        (minimal_config(targets="[]"), "'targets' must contain at least one path or glob pattern"),
        (minimal_config(targets='[""]'), "'targets' must be an array of non-empty strings"),
        (minimal_config(targets='["locales/does-not-exist-*.json"]'), "No target catalogs matched"),
        (
            minimal_config(exclude="'locales/fr.json'"),
            "'exclude' must be an array of non-empty strings",
        ),
        (minimal_config() + "unknown = true\n", "Unknown configuration key(s)"),
        (minimal_config() + "rules = 'strict'\n", "'rules' must be a TOML table"),
        (minimal_config() + "[rules]\nnot-a-rule = 'error'\n", "Unknown rule 'not-a-rule'"),
        (minimal_config() + "[rules]\nmissing = 'fatal'\n", "Invalid severity for rule 'missing'"),
        (minimal_config() + "ignore = 'nope'\n", "'ignore' must be an array"),
        (minimal_config() + "baseline = ''\n", "'baseline' must be a non-empty path string"),
        (minimal_config() + "baseline = 12\n", "'baseline' must be a non-empty path string"),
        (
            minimal_config() + "key_pattern = ''\n",
            "'key_pattern' must be a non-empty regular expression string",
        ),
        (minimal_config() + "key_pattern = '['\n", "Invalid 'key_pattern' regular expression"),
        (
            minimal_config() + "fail_on = 'sometimes'\n",
            "'fail_on' must be one of: error, warning, never",
        ),
        (
            minimal_config() + "[[ignore]]\n",
            "must specify at least one of rule, locale, key or file",
        ),
        (
            minimal_config() + "[[ignore]]\nrule = ''\n",
            "[[ignore]].rule must be a non-empty string",
        ),
        (minimal_config() + "[[ignore]]\nrule = 'typo'\n", "references unknown rule 'typo'"),
        (
            minimal_config() + "[[ignore]]\nkey = 'x'\nextra = 1\n",
            "Unknown key(s) in [[ignore]]: extra",
        ),
        (
            minimal_config() + "[[ignore]]\nkey = 'x'\nreason = 5\n",
            "[[ignore]].reason must be a string",
        ),
        ("source = [unterminated\n", "Cannot parse configuration"),
        ("ignore = [1]\n" + minimal_config(), "Each [[ignore]] entry must be a table"),
    ],
)
def test_invalid_configuration_reports_actionable_errors(
    tmp_path: Path, text: str, fragment: str
) -> None:
    seed_basic(tmp_path)
    config = write_config(tmp_path, text)
    with pytest.raises(ConfigError) as caught:
        load_settings(config)
    assert fragment in str(caught.value)


def test_missing_and_non_utf8_config_files_are_config_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="Configuration file not found"):
        load_settings(tmp_path / "missing.toml")
    bad = tmp_path / "bad.toml"
    bad.write_bytes(b"source = '\xff'\n")
    with pytest.raises(ConfigError, match="Cannot read configuration"):
        load_settings(bad)


def test_config_with_bom_and_dotted_target_names(tmp_path: Path) -> None:
    seed_basic(tmp_path)
    config = tmp_path / "locale-diff-check.toml"
    config.write_bytes(b"\xef\xbb\xbf" + minimal_config().encode("utf-8"))
    assert load_settings(config).targets == ((tmp_path / "locales" / "fr.json").resolve(),)


def test_resolve_catalog_args_supports_globs_sorting_and_source_removal(tmp_path: Path) -> None:
    seed_basic(tmp_path)
    source, targets = resolve_catalog_args("locales/en.json", ["locales/*.json"], tmp_path)
    assert source == (tmp_path / "locales" / "en.json").resolve()
    assert [path.name for path in targets] == ["_partial.json", "de.json", "fr.json"]
    source, targets = resolve_catalog_args(
        str(source), [str(tmp_path / "locales" / "fr.json")], tmp_path
    )
    assert [path.name for path in targets] == ["fr.json"]


@pytest.mark.parametrize(
    ("source", "targets", "fragment"),
    [
        ("locales/en.json", [], "Ad-hoc mode needs a source catalog"),
        ("locales/nope.json", ["locales/fr.json"], "Source catalog not found"),
        ("locales/en.json", ["locales/nope-*.json"], "No target catalogs matched"),
        ("locales/en.json", ["locales/en.json"], "No target catalogs matched"),
    ],
)
def test_resolve_catalog_args_errors(
    tmp_path: Path, source: str, targets: list[str], fragment: str
) -> None:
    seed_basic(tmp_path)
    with pytest.raises(ConfigError, match=fragment.replace("(", "\\(").replace(")", "\\)")):
        resolve_catalog_args(source, targets, tmp_path)
