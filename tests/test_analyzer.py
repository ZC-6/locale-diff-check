"""End-to-end analysis pipeline tests using real catalog files."""

from __future__ import annotations

from pathlib import Path

import pytest

from locale_diff_check import __version__
from locale_diff_check.analyzer import AnalysisError, analyze
from locale_diff_check.baseline import load_baseline
from locale_diff_check.models import IgnoreRule, TargetInfo
from tests.support import (
    issue_keys,
    issue_rules,
    issues_for,
    make_settings,
    messages,
    run_analysis,
    write_json,
)


def test_clean_multilingual_catalog_passes_with_no_findings(tmp_path: Path) -> None:
    source = {
        "greeting": "Hello {{name}}",
        "title": "Welcome back",
        "nested": {"links": ["<b>Docs</b>", "Sign in"]},
        "rows": "{{count}} rows",
    }
    target = {
        "greeting": "Bonjour {{name}}",
        "title": "Content de vous revoir",
        "nested": {"links": ["<b>Docs</b>", "Se connecter"]},
        "rows": "{{count}} lignes",
    }
    result = run_analysis(tmp_path, source, target)
    assert result.active == []
    assert result.errors == 0
    assert result.warnings == 0
    assert result.passed is True
    assert result.source_locale == "en"
    assert result.source_file == "en.json"
    assert result.source_key_count == 5
    assert result.targets == [TargetInfo(locale="fr", file="fr.json", key_count=5)]
    assert result.rule_levels["missing"] == "error"
    assert result.rule_levels["untranslated"] == "off"


def test_missing_empty_and_extra_keys_are_reported_with_messages(tmp_path: Path) -> None:
    result = run_analysis(
        tmp_path,
        {"title": "Title", "body": "Body", "signature": "Regards"},
        {"title": "Titre", "body": "   ", "unexpected": "En trop"},
    )
    assert issue_rules(result) == ["empty", "missing", "extra"]
    assert issue_keys(result, "empty") == ["body"]
    assert issue_keys(result, "missing") == ["signature"]
    assert issue_keys(result, "extra") == ["unexpected"]
    assert messages(result, "empty") == ["Translation is empty or whitespace-only."]
    assert messages(result, "missing") == [
        "Missing translation for a key present in the source catalog."
    ]
    assert messages(result, "extra") == ["Key is not present in the source catalog."]
    assert (result.errors, result.warnings, result.passed) == (2, 1, False)
    assert result.targets[0].key_count == 3
    # Empty strings stop after the empty rule: no cascading whitespace message.
    assert issues_for(result, "whitespace") == []


def test_rules_can_be_turned_off_by_configuration(tmp_path: Path) -> None:
    result = run_analysis(
        tmp_path,
        {"title": "Title", "signature": "Regards"},
        {"title": "Titre", "body": None, "unexpected": "En trop"},
        rules={"missing": "off", "empty": "off", "extra": "off"},
    )
    # A programmatic None value is invalid JSON rather than an empty string.
    assert issue_rules(result) == ["invalid-value"]
    result = run_analysis(
        tmp_path,
        {"title": "Title", "signature": "Regards"},
        {"title": "Titre", "unexpected": "En trop"},
        rules={"missing": "off", "extra": "off"},
    )
    assert result.active == []
    assert result.passed is True
    assert result.rule_levels["missing"] == "off"


def test_severity_and_failure_threshold_are_independent(tmp_path: Path) -> None:
    source = {"brand": "Acme", "tag": "Tag"}
    target = {"brand": "Acme", "tag": "Étiquette"}
    by_default = run_analysis(tmp_path, source, target)
    assert by_default.active == []
    warning = run_analysis(tmp_path, source, target, rules={"untranslated": "warning"})
    assert issue_rules(warning) == ["untranslated"]
    assert issue_keys(warning) == ["brand"]
    assert warning.active[0].severity == "warning"
    assert (warning.errors, warning.warnings) == (0, 1)
    assert messages(warning, "untranslated") == ["Translation is identical to the source value."]
    assert warning.passed is True
    strict = run_analysis(
        tmp_path, source, target, rules={"untranslated": "warning"}, fail_on="warning"
    )
    assert strict.passed is False
    relaxed = run_analysis(tmp_path, source, {"tag": "Étiquette"}, fail_on="never")
    assert issue_rules(relaxed) == ["missing"]
    assert relaxed.errors == 1
    assert relaxed.passed is True


def test_placeholder_missing_and_unexpected_are_reported(tmp_path: Path) -> None:
    result = run_analysis(
        tmp_path,
        {"greet": "Hello {name}"},
        {"greet": "Bonjour {nom}"},
    )
    found = issues_for(result, "placeholder")
    assert len(found) == 1
    assert found[0].issue.pointer == "/greet"
    assert found[0].issue.key == "greet"
    assert "missing {name}" in found[0].issue.message
    assert "unexpected {nom}" in found[0].issue.message
    assert issue_rules(result) == ["placeholder"]


def test_typed_icu_messages_use_icu_argument_parity_instead_of_single_brace_rule(
    tmp_path: Path,
) -> None:
    source = {"items": "{count, plural, one {# item} other {# items}} for {name}"}
    target = {"items": "{count, plural, one {# article} other {# articles}} pour {qui}"}
    result = run_analysis(tmp_path, source, target)
    assert issue_rules(result) == ["icu"]
    message = result.active[0].issue.message
    assert message.startswith("ICU argument mismatch:")
    assert "name" in message
    assert "qui" in message
    assert issues_for(result, "placeholder") == []


def test_invalid_icu_on_either_side_is_reported_without_argument_comparison(tmp_path: Path) -> None:
    bad_target = run_analysis(
        tmp_path,
        {"items": "{count, plural, one {# item} other {# items}}"},
        {"items": "{count, plural, one {# article}"},
    )
    assert issue_rules(bad_target) == ["icu"]
    assert bad_target.active[0].issue.locale == "fr"
    assert bad_target.active[0].issue.message.startswith("Invalid ICU message:")

    bad_source = run_analysis(
        tmp_path,
        {"items": "{count, plural, one {# article}"},
        {"items": "{count, plural, other {{count} articles}}"},
    )
    assert issue_rules(bad_source) == ["icu"]
    assert bad_source.active[0].issue.locale == "en"
    assert bad_source.active[0].issue.file == "en.json"
    assert bad_source.active[0].issue.pointer == "/items"
    assert bad_source.active[0].issue.message.startswith("Invalid ICU message:")


def test_html_markup_difference_is_reported(tmp_path: Path) -> None:
    result = run_analysis(
        tmp_path,
        {"bold": "Click <b>here</b> now"},
        {"bold": "Cliquez ici maintenant"},
    )
    assert issue_rules(result) == ["html"]
    issue = result.active[0].issue
    assert issue.key == "bold"
    assert issue.pointer == "/bold"
    assert issue.message == "HTML markup differs from source: missing </b>, <b>."


def test_only_leading_or_trailing_whitespace_differences_are_reported(tmp_path: Path) -> None:
    result = run_analysis(
        tmp_path,
        {"a": " Hello ", "b": "Hello ", "c": "Hello"},
        {"a": "Hello", "b": "Bonjour ", "c": " Bonjour"},
    )
    assert issue_rules(result) == ["whitespace", "whitespace"]
    assert issue_keys(result, "whitespace") == ["a", "c"]
    assert (
        messages(result, "whitespace")
        == ["Leading or trailing whitespace differs from source."] * 2
    )


def test_key_convention_checks_flattened_source_keys_only_when_enabled(tmp_path: Path) -> None:
    source = {
        "hello_world": "Hi",
        "Bad-Key": "Bad",
        "nested": {"goodName": "Name", "fine_key": "Fine"},
    }
    target = {
        "hello_world": "Salut",
        "Bad-Key": "Mauvais",
        "nested": {"goodName": "Nom", "fine_key": "Bien"},
    }
    default = run_analysis(tmp_path, source, target)
    assert default.active == []
    checked = run_analysis(tmp_path, source, target, rules={"key-convention": "warning"})
    assert issue_rules(checked) == ["key-convention", "key-convention"]
    assert issue_keys(checked, "key-convention") == ["Bad-Key", "nested.goodName"]
    assert [item.issue.file for item in checked.active] == ["en.json", "en.json"]
    assert [item.issue.pointer for item in checked.active] == ["/Bad-Key", "/nested/goodName"]
    assert all(item.severity == "warning" for item in checked.active)
    assert checked.active[0].issue.message.startswith(
        "Key does not match the configured key_pattern"
    )
    custom = run_analysis(
        tmp_path,
        {"lowercase": "Fine", "UPPER": "Also fine?"},
        {"lowercase": "Bien", "UPPER": "Aussi"},
        rules={"key-convention": "warning"},
        key_pattern="^[a-z]+$",
    )
    assert issue_keys(custom, "key-convention") == ["UPPER"]


def test_duplicate_and_invalid_target_values_are_reported(tmp_path: Path) -> None:
    source_path = write_json(
        tmp_path / "en.json", {"title": "Title", "nav": {"home": "Home"}, "ok": "OK"}
    )
    target_path = tmp_path / "fr.json"
    target_path.write_text(
        '{"title": "Titre", "title": "Titre bis", "nav": {"home": "Accueil"}, "ok": "Parfait"}',
        encoding="utf-8",
    )
    settings = make_settings(tmp_path, source_path, [target_path])
    duplicate = analyze(settings, version=__version__)
    assert issue_rules(duplicate) == ["duplicate-key"]
    assert duplicate.active[0].issue.locale == "fr"
    assert duplicate.active[0].issue.pointer == "/title"
    assert duplicate.active[0].issue.key == "title"
    assert duplicate.targets[0].key_count == 3

    write_json(target_path, {"title": "Titre", "nav": 42, "ok": "Parfait", "ghost": "Fantôme"})
    mixed = analyze(settings, version=__version__)
    assert set(issue_rules(mixed)) == {"invalid-value", "missing", "extra"}
    invalid = issues_for(mixed, "invalid-value")
    assert len(invalid) == 1
    assert invalid[0].issue.pointer == "/nav"
    assert invalid[0].issue.locale == "fr"
    assert issue_keys(mixed, "missing") == ["nav.home"]
    assert issue_keys(mixed, "extra") == ["ghost"]


def test_invalid_source_structure_and_bad_target_root_do_not_cascade(tmp_path: Path) -> None:
    source = {"nav": 42, "ok": "OK"}
    # The source has an invalid non-string value at /nav, so the target's
    # flattened /nav value is not also reported as an extra key.
    invalid_source = run_analysis(tmp_path, source, {"nav": "Nav", "ok": "D'accord"})
    assert issue_rules(invalid_source) == ["invalid-value"]
    assert invalid_source.active[0].issue.locale == "en"
    assert invalid_source.active[0].issue.pointer == "/nav"
    assert invalid_source.source_key_count == 1

    root_list = run_analysis(tmp_path, {"title": "Title"}, [])
    assert issue_rules(root_list) == ["invalid-value"]
    assert root_list.active[0].issue.pointer == ""
    assert root_list.targets[0].key_count == 0
    assert root_list.errors == 1


def test_syntax_error_in_target_is_a_single_parse_error(tmp_path: Path) -> None:
    source_path = write_json(tmp_path / "en.json", {"title": "Title", "other": "Other"})
    target_path = tmp_path / "fr.json"
    target_path.write_text('{"title": "Titre",\n "other": }', encoding="utf-8")
    settings = make_settings(tmp_path, source_path, [target_path])
    result = analyze(settings, version=__version__)
    assert issue_rules(result) == ["parse-error"]
    issue = result.active[0].issue
    assert issue.locale == "fr"
    assert issue.file == "fr.json"
    assert issue.pointer == ""
    assert result.targets[0].key_count == 0
    assert result.errors == 1


def test_unreadable_or_invalid_source_cannot_be_analyzed(tmp_path: Path) -> None:
    target_path = write_json(tmp_path / "fr.json", {"title": "Titre"})
    missing = tmp_path / "missing.json"
    with pytest.raises(AnalysisError, match="Cannot analyze source catalog"):
        analyze(make_settings(tmp_path, missing, [target_path]), version=__version__)
    bad = tmp_path / "en.json"
    bad.write_text("[not json", encoding="utf-8")
    with pytest.raises(AnalysisError, match="Cannot analyze source catalog en.json"):
        analyze(make_settings(tmp_path, bad, [target_path]), version=__version__)


def test_ignore_rules_suppress_matching_findings_and_are_counted(tmp_path: Path) -> None:
    result = run_analysis(
        tmp_path,
        {"skip": "Skip", "keep": "Keep", "other": "Other"},
        {"keep": "Garder", "other": "Autre", "ghost": "Fantôme"},
        rules={"extra": "off"},
        ignore=(IgnoreRule(rule="missing", locale="fr", key="sk*", reason="tracked"),),
    )
    assert result.active == []
    assert result.ignored_count == 1
    assert result.passed is True
    both = run_analysis(
        tmp_path,
        {"skip": "Skip", "keep": "Keep", "other": "Other"},
        {"keep": "Garder", "other": "Autre", "ghost": "Fantôme"},
        ignore=(
            IgnoreRule(rule="missing", key="skip"),
            IgnoreRule(rule="extra", locale="f?", key="ghost"),
        ),
    )
    assert both.active == []
    assert both.ignored_count == 2


def test_update_baseline_records_findings_and_then_suppresses_them(tmp_path: Path) -> None:
    baseline_path = tmp_path / "baseline.json"
    source = {"a": "A", "b": "B", "c": "C"}
    target = {"a": "A1", "c": "C1"}
    updated = run_analysis(
        tmp_path,
        source,
        target,
        update_baseline=True,
        baseline_path=baseline_path,
    )
    assert baseline_path.is_file()
    assert updated.active == []
    assert updated.baselined_count == 1
    assert updated.baseline_stale == 0
    assert updated.passed is True
    baseline = load_baseline(baseline_path)
    assert baseline.count == 1

    again = run_analysis(tmp_path, source, target, baseline=baseline, baseline_path=baseline_path)
    assert again.active == []
    assert again.baselined_count == 1
    assert again.baseline_stale == 0
    assert again.passed is True


def test_new_findings_fail_while_resolved_baseline_entries_become_stale(tmp_path: Path) -> None:
    baseline_path = tmp_path / "baseline.json"
    source = {"a": "A", "b": "B", "c": "C", "d": "D"}
    target = {"a": "A1"}
    captured = run_analysis(
        tmp_path, source, target, update_baseline=True, baseline_path=baseline_path
    )
    assert captured.baselined_count == 3
    baseline = load_baseline(baseline_path)

    # Resolve "b" but introduce a new missing key "e".
    new_target = {"a": "A1", "b": "B1"}
    changed = run_analysis(
        tmp_path,
        {**source, "e": "E"},
        new_target,
        baseline=baseline,
        baseline_path=baseline_path,
    )
    assert issue_keys(changed, "missing") == ["e"]
    assert changed.baselined_count == 2  # c and d remain
    assert changed.baseline_stale == 1  # b was fixed
    assert changed.passed is False

    # Changing only the severity does not invalidate a baseline fingerprint.
    reweighted = run_analysis(
        tmp_path,
        source,
        {"a": "A1", "b": "B1", "c": "C1"},
        baseline=baseline,
        baseline_path=baseline_path,
        rules={"missing": "warning"},
    )
    assert issues_for(reweighted, "missing") == []
    assert reweighted.baselined_count == 1  # only baselined d is still reported
    assert reweighted.baseline_stale == 2  # b and c were fixed
    assert reweighted.passed is True


def test_ignored_findings_are_never_written_to_the_baseline(tmp_path: Path) -> None:
    baseline_path = tmp_path / "baseline.json"
    result = run_analysis(
        tmp_path,
        {"skip": "Skip", "keep": "Keep"},
        {"keep": "K1"},
        update_baseline=True,
        baseline_path=baseline_path,
        ignore=(IgnoreRule(rule="missing", key="skip"),),
    )
    assert result.ignored_count == 1
    assert result.baselined_count == 0
    assert load_baseline(baseline_path).count == 0


def test_updating_baseline_requires_a_configured_path(tmp_path: Path) -> None:
    with pytest.raises(AnalysisError, match="update-baseline needs a baseline path"):
        run_analysis(tmp_path, {"a": "A"}, {"a": "B"}, update_baseline=True)
