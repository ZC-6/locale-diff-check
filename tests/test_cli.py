"""Black-box tests for the CLI, calling ``main`` in a temporary working directory."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from locale_diff_check import __version__
from locale_diff_check.baseline import load_baseline
from locale_diff_check.cli import main, rules_table
from locale_diff_check.reporters import FORMATS
from locale_diff_check.rules import RULES
from tests.support import write_json


def seed_findings(directory: Path) -> None:
    write_json(directory / "locales" / "en.json", {"hello": "Hello {name}", "farewell": "Goodbye"})
    write_json(directory / "locales" / "fr.json", {"hello": "Bonjour", "extra": "En trop"})


def test_list_rules_prints_all_rules_and_defaults(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--list-rules"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "RULE" in captured.out and "DEFAULT" in captured.out and "SUMMARY" in captured.out
    for rule in RULES:
        line = next(item for item in captured.out.splitlines() if item.startswith(rule.id + " "))
        assert rule.default in line
        assert rule.summary in line
    assert rules_table() == captured.out
    assert main(["--list-rules"]) == 0
    assert capsys.readouterr().out == captured.out


def test_version_and_invalid_format_use_argparse_exit(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as version_exit:
        main(["--version"])
    assert version_exit.value.code == 0
    assert __version__ in capsys.readouterr().out
    with pytest.raises(SystemExit) as bad_format:
        main(["--format", "xml", "a.json", "b.json"])
    assert bad_format.value.code == 2
    captured = capsys.readouterr()
    assert "invalid choice" in captured.err
    assert captured.out == ""


def test_ad_hoc_clean_run_prints_passing_text_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "locales" / "en.json", {"hello": "Hello", "bye": "Goodbye"})
    write_json(tmp_path / "locales" / "fr.json", {"hello": "Bonjour", "bye": "Au revoir"})
    assert main(["locales/en.json", "locales/fr.json"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert f"locale-diff-check {__version__} - localization QA for JSON catalogs" in captured.out
    assert "SOURCE  locales/en.json (en): 2 keys" in captured.out
    assert "TARGET  locales/fr.json (fr)" in captured.out
    assert "Summary: 0 errors, 0 warnings, 0 ignored, 0 baselined." in captured.out
    assert "PASS: no active issues." in captured.out


def test_findings_produce_text_report_and_exit_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    seed_findings(tmp_path)
    assert main(["locales/en.json", "locales/fr.json"]) == 1
    captured = capsys.readouterr()
    assert captured.err == ""
    out = captured.out
    assert "locales/fr.json (fr)" in out
    assert "ERROR   missing" in out or "ERROR   missing " in out
    assert "/farewell" in out and "/hello" in out and "/extra" in out
    assert "Missing translation for a key present in the source catalog." in out
    assert "Summary: 2 errors, 1 warning, 0 ignored, 0 baselined." in out
    assert "WARNING extra" in out
    assert "FAIL: active issues meet the 'error' failure threshold." in out


@pytest.mark.parametrize("report_format", FORMATS)
def test_every_format_is_selectable_from_cli(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    report_format: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    seed_findings(tmp_path)
    assert main(["--format", report_format, "locales/en.json", "locales/fr.json"]) == 1
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out.strip()
    if report_format in {"json", "sarif"}:
        parsed = json.loads(captured.out)
        assert isinstance(parsed, dict)
    if report_format == "github":
        assert captured.out.count("::error ") == 2
        assert captured.out.count("::warning ") == 1
    if report_format == "markdown":
        assert "# Localization QA report" in captured.out
        assert "**Result:** **FAIL**" in captured.out


def test_json_cli_report_contains_structured_findings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    seed_findings(tmp_path)
    assert main(["--format", "json", "locales/en.json", "locales/fr.json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["schemaVersion"] == 1
    assert report["tool"]["name"] == "locale-diff-check"
    assert report["tool"]["version"] == __version__
    assert report["summary"]["errors"] == 2
    assert report["summary"]["warnings"] == 1
    assert report["summary"]["passed"] is False
    assert report["summary"]["sourceKeys"] == 2
    assert report["targets"] == [{"locale": "fr", "file": "locales/fr.json", "keys": 2}]
    assert [issue["rule"] for issue in report["issues"]] == ["placeholder", "missing", "extra"]
    assert all(len(issue["fingerprint"]) == 32 for issue in report["issues"])


def test_output_writes_utf8_to_a_nested_file_and_dash_means_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "locales" / "en.json", {"hello": "Hello"})
    write_json(tmp_path / "locales" / "fr.json", {"hello": "Bonjour", "extra": "Été"})
    report_path = tmp_path / "artifacts" / "reports" / "report.json"
    code = main(
        [
            "--format",
            "json",
            "--fail-on",
            "warning",
            "--output",
            "artifacts/reports/report.json",
            "locales/en.json",
            "locales/fr.json",
        ]
    )
    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert report_path.is_file()
    parsed = json.loads(report_path.read_text(encoding="utf-8"))
    assert parsed["issues"][0]["message"] == "Key is not present in the source catalog."
    assert parsed["issues"][0]["key"] == "extra"
    assert "Été" not in report_path.read_text(encoding="utf-8")  # messages only, no translated copy
    assert (
        main(
            [
                "--format",
                "json",
                "--fail-on",
                "warning",
                "-o",
                "-",
                "locales/en.json",
                "locales/fr.json",
            ]
        )
        == 1
    )
    second = capsys.readouterr()
    assert second.out == report_path.read_text(encoding="utf-8")
    assert second.err == ""
    assert not (tmp_path / "-").exists()


def test_rule_overrides_and_fail_on_control_the_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "en.json", {"a": "A", "b": "B"})
    write_json(tmp_path / "fr.json", {"a": "A2"})
    assert main(["--rule", "missing=off", "en.json", "fr.json"]) == 0
    captured = capsys.readouterr()
    assert "Summary: 0 errors, 0 warnings, 0 ignored, 0 baselined." in captured.out
    assert "PASS: no active issues." in captured.out

    write_json(tmp_path / "en.json", {"a": "Same"})
    write_json(tmp_path / "fr.json", {"a": "Same"})
    assert (
        main(["--rule", "untranslated=warning", "--fail-on", "warning", "en.json", "fr.json"]) == 1
    )
    captured = capsys.readouterr()
    assert "WARNING untranslated" in captured.out
    assert "Summary: 0 errors, 1 warning, 0 ignored, 0 baselined." in captured.out
    assert "FAIL: active issues meet the 'warning' failure threshold." in captured.out
    assert main(["--rule", "untranslated=warning", "en.json", "fr.json"]) == 0
    captured = capsys.readouterr()
    assert "PASS: active issues do not reach the 'error' failure threshold." in captured.out
    assert main(["--fail-on", "never", "--rule", "missing=error", "en.json", "fr.json"]) == 0
    # The files match now, so introduce a real error to exercise --fail-on never.
    write_json(tmp_path / "fr.json", {"a": "Différent"})
    write_json(tmp_path / "en.json", {"a": "Same", "b": "Missing"})
    assert main(["--fail-on", "never", "en.json", "fr.json"]) == 0
    captured = capsys.readouterr()
    assert "Summary: 1 error, 0 warnings, 0 ignored, 0 baselined." in captured.out
    assert "PASS: active issues do not reach the 'never' failure threshold." in captured.out
    assert main(["en.json", "fr.json"]) == 1


@pytest.mark.parametrize(
    ("args", "fragment"),
    [
        (["--rule", "missing", "en.json", "fr.json"], "Invalid --rule value"),
        (["--rule", "typo=off", "en.json", "fr.json"], "unknown rule 'typo'"),
        (["--rule", "missing=fatal", "en.json", "fr.json"], "Invalid severity for rule 'missing'"),
        (["--key-pattern", "[", "en.json", "fr.json"], "Invalid --key-pattern regular expression"),
        (["--update-baseline", "en.json", "fr.json"], "--update-baseline requires a baseline path"),
        (["nope.json", "fr.json"], "Source catalog not found"),
        ([], "No target catalogs"),
        (["--source", "en.json"], "Ad-hoc mode needs a source catalog and at least one target"),
        (["--target", "fr.json"], "No source catalog"),
        (
            ["--baseline", "missing-baseline.json", "en.json", "fr.json"],
            "Baseline file not found",
        ),
    ],
)
def test_usage_and_configuration_errors_exit_two(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    fragment: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "en.json", {"a": "A"})
    write_json(tmp_path / "fr.json", {"a": "B"})
    with pytest.raises(SystemExit) as exited:
        main(args)
    assert exited.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error:" in captured.err
    assert fragment in captured.err


def test_unreadable_source_is_an_analysis_failure_exit_one_not_usage_exit_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "en.json").write_text("[not valid json", encoding="utf-8")
    write_json(tmp_path / "fr.json", {"a": "B"})
    assert main(["en.json", "fr.json"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error: Cannot analyze source catalog en.json" in captured.err


def test_nearest_config_is_discovered_from_a_nested_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    nested = project / "src" / "deep"
    nested.mkdir(parents=True)
    write_json(project / "locales" / "en.json", {"hello": "Hello"})
    write_json(project / "locales" / "fr.json", {"hello": "Bonjour"})
    (project / "locale-diff-check.toml").write_text(
        "source = 'locales/en.json'\ntargets = ['locales/fr.json']\n", encoding="utf-8"
    )
    monkeypatch.chdir(nested)
    assert main([]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "SOURCE  locales/en.json (en): 1 keys" in captured.out
    assert "TARGET  locales/fr.json (fr)" in captured.out
    assert "PASS: no active issues." in captured.out


def test_explicit_config_path_works_from_another_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    other = tmp_path / "elsewhere"
    other.mkdir()
    write_json(project / "locales" / "en.json", {"hello": "Hello"})
    write_json(project / "locales" / "fr.json", {"hello": "Bonjour"})
    config = project / "locale-diff-check.toml"
    config.write_text(
        "source = 'locales/en.json'\ntargets = ['locales/fr.json']\n", encoding="utf-8"
    )
    monkeypatch.chdir(other)
    assert main(["--config", str(config)]) == 0
    captured = capsys.readouterr()
    assert "SOURCE  locales/en.json (en): 1 keys" in captured.out
    assert captured.err == ""


def test_source_and_target_options_override_positional_style(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "en.json", {"hello": "Hello"})
    write_json(tmp_path / "fr.json", {"hello": "Bonjour"})
    write_json(tmp_path / "de.json", {"hello": "Hallo"})
    assert main(["--source", "en.json", "--target", "fr.json", "--target", "de.json"]) == 0
    captured = capsys.readouterr()
    assert "TARGET  de.json (de)" in captured.out
    assert "TARGET  fr.json (fr)" in captured.out
    assert "PASS: no active issues." in captured.out
    # With --source present, positionals are targets as well.
    assert main(["--source", "en.json", "fr.json", "--target", "de.json"]) == 0
    captured = capsys.readouterr()
    assert captured.out.count("TARGET  ") == 2
    assert captured.err == ""


def test_cli_target_override_replaces_configured_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_json(tmp_path / "locales" / "en.json", {"hello": "Hello"})
    write_json(tmp_path / "locales" / "fr.json", {"hello": "Bonjour"})
    write_json(tmp_path / "locales" / "de.json", {"hello": "Hallo"})
    (tmp_path / "locale-diff-check.toml").write_text(
        "source = 'locales/en.json'\ntargets = ['locales/fr.json', 'locales/de.json']\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    # The override is resolved relative to the current working directory.
    assert main(["--target", "locales/fr.json"]) == 0
    captured = capsys.readouterr()
    assert "TARGET  locales/fr.json (fr)" in captured.out
    assert "de.json" not in captured.out


def test_cli_baseline_update_then_suppression_then_new_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "locales" / "en.json", {"a": "A", "b": "B"})
    write_json(tmp_path / "locales" / "fr.json", {"a": "A1"})
    baseline_path = tmp_path / "known.json"
    base_args = ["--baseline", str(baseline_path), "locales/en.json", "locales/fr.json"]
    assert main([*base_args[:2], "--update-baseline", "--format", "json", *base_args[2:]]) == 0
    captured = capsys.readouterr()
    assert "updated baseline" in captured.err and "1 issue(s)" in captured.err
    report = json.loads(captured.out)
    assert report["summary"]["baselined"] == 1
    assert report["summary"]["errors"] == 0
    assert report["summary"]["passed"] is True
    assert load_baseline(baseline_path).count == 1

    assert (
        main(
            [
                "--baseline",
                str(baseline_path),
                "--format",
                "json",
                "locales/en.json",
                "locales/fr.json",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    report = json.loads(captured.out)
    assert report["issues"] == []
    assert report["summary"]["baselined"] == 1

    write_json(tmp_path / "locales" / "en.json", {"a": "A", "b": "B", "c": "C"})
    assert (
        main(
            [
                "--baseline",
                str(baseline_path),
                "--format",
                "json",
                "locales/en.json",
                "locales/fr.json",
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert [issue["key"] for issue in report["issues"]] == ["c"]
    assert report["summary"]["baselined"] == 1
    assert report["summary"]["errors"] == 1


def test_source_option_reuses_configured_targets_and_excludes_the_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "en.json", {"hello": "Hello"})
    write_json(tmp_path / "fr.json", {"hello": "Bonjour"})
    write_json(tmp_path / "de.json", {"hello": "Hallo"})
    # The file-level source is replaced by --source. The configured targets
    # survive, except that a file is never analyzed as a target of itself.
    (tmp_path / "locale-diff-check.toml").write_text(
        "source = 'de.json'\ntargets = ['en.json', 'fr.json', 'de.json']\n", encoding="utf-8"
    )
    assert main(["--source", "en.json"]) == 0
    captured = capsys.readouterr()
    assert "SOURCE  en.json (en): 1 keys" in captured.out
    assert "TARGET  fr.json (fr)" in captured.out
    assert "TARGET  en.json" not in captured.out
    assert "TARGET  de.json" not in captured.out
    assert "PASS: no active issues." in captured.out
    assert captured.err == ""


def test_valid_key_pattern_override_is_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "en.json", {"Good": "Hello", "bad-key": "No"})
    write_json(tmp_path / "fr.json", {"Good": "Bonjour", "bad-key": "Non"})
    args = [
        "--rule",
        "key-convention=warning",
        "--key-pattern",
        "^[A-Z][A-Za-z]*$",
        "en.json",
        "fr.json",
    ]
    assert main(args) == 0
    captured = capsys.readouterr()
    assert "WARNING key-convention" in captured.out
    assert "bad-key" in captured.out
    assert "Summary: 0 errors, 1 warning, 0 ignored, 0 baselined." in captured.out
    assert main([*args, "--fail-on", "warning"]) == 1


def test_absolute_output_path_and_output_write_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "en.json", {"hello": "Hello"})
    write_json(tmp_path / "fr.json", {"hello": "Bonjour"})
    report_path = tmp_path / "reports" / "summary.txt"
    assert main(["--output", str(report_path), "en.json", "fr.json"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "PASS: no active issues." in report_path.read_text(encoding="utf-8")

    existing_directory = tmp_path / "report-dir"
    existing_directory.mkdir()
    assert main(["--output", str(existing_directory), "en.json", "fr.json"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error: cannot write report:" in captured.err


def test_update_baseline_write_failure_is_a_usage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "en.json", {"hello": "Hello"})
    write_json(tmp_path / "fr.json", {"hello": "Bonjour"})
    write_json(tmp_path / "de.json", {"hello": "Hallo", "extra": "Zusatz"})
    baseline_directory = tmp_path / "baseline-is-a-directory"
    baseline_directory.mkdir()
    with pytest.raises(SystemExit) as caught:
        main(
            [
                "--baseline",
                str(baseline_directory),
                "--update-baseline",
                "en.json",
                "fr.json",
                "de.json",
            ]
        )
    assert caught.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error: Cannot write baseline file" in captured.err
