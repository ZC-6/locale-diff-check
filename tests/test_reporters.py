"""Tests for every report renderer: text, JSON, Markdown, SARIF and annotations."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from urllib.parse import quote

import pytest

from locale_diff_check import PROJECT_URL
from locale_diff_check.models import AnalysisResult, Diagnostic, Issue, TargetInfo
from locale_diff_check.reporters import (
    FORMATS,
    FORMATTERS,
    github,
    json_report,
    markdown,
    render,
    sarif,
    text,
)
from locale_diff_check.rules import DEFAULT_RULES, RULES

_MISSING_MESSAGE = "Missing translation for a key present in the source catalog."


def diag(severity: str = "error", **overrides: object) -> Diagnostic:
    values: dict[str, object] = {
        "rule": "missing",
        "locale": "fr",
        "file": "locales/fr.json",
        "pointer": "/nav/title",
        "key": "nav.title",
        "message": _MISSING_MESSAGE,
    }
    values.update(overrides)
    return Diagnostic(issue=Issue(**values), severity=severity)  # type: ignore[arg-type]


def make_result(
    active: Iterable[Diagnostic] = (),
    *,
    version: str = "9.9.9",
    source_locale: str = "en",
    source_file: str = "locales/en.json",
    source_key_count: int = 4,
    targets: list[TargetInfo] | None = None,
    ignored: int = 0,
    baselined: int = 0,
    stale: int = 0,
    fail_on: str = "error",
    rule_levels: Mapping[str, str] | None = None,
) -> AnalysisResult:
    return AnalysisResult(
        version=version,
        source_locale=source_locale,
        source_file=source_file,
        source_key_count=source_key_count,
        targets=targets
        if targets is not None
        else [
            TargetInfo(locale="fr", file="locales/fr.json", key_count=3),
            TargetInfo(locale="de", file="locales/de.json", key_count=4),
        ],
        active=list(active),
        ignored_count=ignored,
        baselined_count=baselined,
        baseline_stale=stale,
        fail_on=fail_on,
        rule_levels=dict(DEFAULT_RULES if rule_levels is None else rule_levels),
    )


def test_registry_has_all_formats_and_dispatches_to_the_matching_renderer() -> None:
    assert FORMATS == ("text", "json", "markdown", "sarif", "github")
    assert tuple(FORMATTERS) == FORMATS
    assert {
        "text": text.render,
        "json": json_report.render,
        "markdown": markdown.render,
        "sarif": sarif.render,
        "github": github.render,
    } == FORMATTERS
    result = make_result()
    for report_format in FORMATS:
        assert callable(FORMATTERS[report_format])
        assert render(report_format, result) == FORMATTERS[report_format](result)
    with pytest.raises(KeyError):
        render("html", result)


def test_text_report_groups_active_issues_by_file_and_summarizes() -> None:
    result = make_result(
        [
            diag("error", rule="missing", pointer="/account/title", key="account.title"),
            diag(
                "warning",
                rule="placeholder",
                pointer="/greet",
                key="greet",
                message="Placeholder mismatch: missing {name}.",
                line=7,
                column=2,
            ),
            diag(
                "error",
                rule="extra",
                locale="de",
                file="locales/de.json",
                pointer="/oops",
                key="oops",
                message="Key is not present in the source catalog.",
            ),
        ],
        version="2.0.0",
        ignored=1,
        baselined=2,
        stale=2,
    )
    output = text.render(result)
    assert output.endswith("\n")
    assert output.startswith("locale-diff-check 2.0.0 - localization QA for JSON catalogs\n\n")
    assert "\nSOURCE  locales/en.json (en): 4 keys\n" in output
    assert "TARGET  locales/fr.json (fr)\nTARGET  locales/de.json (de)\n" in output
    fr_section = "locales/fr.json (fr)"
    de_section = "locales/de.json (de)"
    assert fr_section in output and de_section in output
    assert output.index(fr_section) < output.index(de_section)
    assert "  ERROR   missing         /account/title  " + _MISSING_MESSAGE in output
    assert (
        "  WARNING placeholder     /greet  Placeholder mismatch: missing {name}. (line 7, column 2)"
        in output
    )
    assert "  ERROR   extra           /oops  Key is not present in the source catalog." in output
    assert output.count("(line 7, column 2)") == 1
    assert "Summary: 2 errors, 1 warning, 1 ignored, 2 baselined." in output
    assert (
        "Baseline: 2 stale entries are no longer reported; run --update-baseline to refresh."
        in output
    )
    assert "FAIL: active issues meet the 'error' failure threshold." in output
    assert "PASS:" not in output


def test_text_report_pluralization_empty_pointer_and_stale_singular() -> None:
    result = make_result(
        [
            diag(
                "warning",
                rule="invalid-value",
                pointer="",
                key="",
                message="Leaf value is not a string.",
            )
        ],
        ignored=5,
        baselined=6,
        stale=1,
    )
    output = text.render(result)
    assert "  WARNING invalid-value   /  Leaf value is not a string." in output
    assert "(line " not in output
    assert "Summary: 0 errors, 1 warning, 5 ignored, 6 baselined." in output
    assert (
        "Baseline: 1 stale entry is no longer reported; run --update-baseline to refresh." in output
    )
    assert "PASS: active issues do not reach the 'error' failure threshold." in output
    assert "FAIL:" not in output


def test_text_report_clean_and_relaxed_results() -> None:
    clean = text.render(make_result())
    assert "Summary: 0 errors, 0 warnings, 0 ignored, 0 baselined." in clean
    assert "PASS: no active issues." in clean
    assert "Baseline:" not in clean
    assert "FAIL:" not in clean

    relaxed = text.render(make_result([diag("error")], fail_on="never"))
    assert "PASS: active issues do not reach the 'never' failure threshold." in relaxed
    assert "FAIL:" not in relaxed

    strict = text.render(make_result([diag("warning", rule="extra")], fail_on="warning"))
    assert "FAIL: active issues meet the 'warning' failure threshold." in strict


def test_json_report_is_stable_utf8_and_carries_full_issue_identity() -> None:
    first = diag(
        "error",
        rule="placeholder",
        locale="fr-CA",
        file="locales/fr-CA.json",
        pointer="/a~1b",
        key="a/b",
        message='Déjà <vu> & "quoted".',
        line=3,
        column=4,
    )
    second = diag("warning", rule="extra", pointer="/z", key="z", message="Unexpected key.")
    result = make_result(
        [first, second], version="2.0.0", ignored=2, baselined=1, stale=1, fail_on="warning"
    )
    output = json_report.render(result)
    assert output.endswith("\n")
    assert 'Déjà <vu> & \\"quoted\\".' in output  # real Unicode, not \\u escapes
    parsed = json.loads(output)
    assert parsed == json_report.to_dict(result)
    assert parsed["schemaVersion"] == 1
    assert parsed["tool"] == {
        "name": "locale-diff-check",
        "version": "2.0.0",
        "informationUri": PROJECT_URL,
    }
    assert parsed["summary"] == {
        "errors": 1,
        "warnings": 1,
        "ignored": 2,
        "baselined": 1,
        "baselineStale": 1,
        "failOn": "warning",
        "passed": False,
        "sourceLocale": "en",
        "sourceFile": "locales/en.json",
        "sourceKeys": 4,
        "targets": 2,
    }
    assert parsed["targets"] == [
        {"locale": "fr", "file": "locales/fr.json", "keys": 3},
        {"locale": "de", "file": "locales/de.json", "keys": 4},
    ]
    assert parsed["issues"][0] == {
        "rule": "placeholder",
        "severity": "error",
        "locale": "fr-CA",
        "file": "locales/fr-CA.json",
        "key": "a/b",
        "pointer": "/a~1b",
        "message": 'Déjà <vu> & "quoted".',
        "line": 3,
        "column": 4,
        "fingerprint": first.issue.fingerprint(),
    }
    assert len(parsed["issues"]) == 2
    assert parsed["issues"][1]["rule"] == "extra"
    assert parsed["issues"][1]["severity"] == "warning"
    assert parsed["issues"][1]["line"] is None
    assert parsed["issues"][1]["column"] is None
    assert parsed["issues"][1]["fingerprint"] != first.issue.fingerprint()


def test_json_report_for_a_clean_result_has_empty_issue_list_and_passed_true() -> None:
    result = make_result(ignored=1, baselined=3)
    parsed = json.loads(json_report.render(result))
    assert parsed["issues"] == []
    assert parsed["summary"]["errors"] == 0
    assert parsed["summary"]["warnings"] == 0
    assert parsed["summary"]["ignored"] == 1
    assert parsed["summary"]["baselined"] == 3
    assert parsed["summary"]["passed"] is True


def test_markdown_report_escapes_cells_and_renders_catalog_counts() -> None:
    unsafe = diag(
        "warning",
        rule="extra<&>",
        locale="pt|BR",
        file="locales/fr.json",
        pointer="/weird",
        key="nav.<b>&|x",
        message="Missing | <script>\nsecond line & more",
    )
    other = diag(
        "error",
        rule="missing",
        locale="fr",
        pointer="/farewell",
        key="farewell",
        message="Missing translation.",
    )
    result = make_result(
        [unsafe, other],
        source_file="src/<en>&.json",
        stale=1,
        ignored=3,
        baselined=2,
    )
    output = markdown.render(result)
    assert output.endswith("\n")
    assert output.startswith("# Localization QA report\n\n")
    assert "**Result:** **FAIL** (fail-on: `error`)" in output
    assert "- **Source:** src/&lt;en&gt;&amp;.json (locale `en`, 4 keys)" in output
    assert "- **Targets:** 2" in output
    assert "- **Errors:** 1 | **Warnings:** 1 | **Ignored:** 3 | **Baselined:** 2" in output
    assert "- **Stale baseline entries:** 1" in output
    assert "| Catalog | Locale | File | Keys | Errors | Warnings |" in output
    assert "| Source | en | src/&lt;en&gt;&amp;.json | 4 | 0 | 0 |" in output
    assert "| Target | fr | locales/fr.json | 3 | 1 | 1 |" in output
    assert "| Target | de | locales/de.json | 4 | 0 | 0 |" in output
    assert "## Issues" in output
    assert (
        "| warning | extra&lt;&amp;&gt; | pt&#124;BR | locales/fr.json | "
        "nav.&lt;b&gt;&amp;&#124;x | Missing &#124; &lt;script&gt; second line &amp; more |"
    ) in output
    assert (
        "| error | missing | fr | locales/fr.json | farewell | Missing translation. |"
    ) in output
    assert "<script>" not in output
    assert "second line\n" not in output
    assert "_Generated by locale-diff-check 9.9.9._" in output


def test_markdown_report_uses_pointer_fallback_and_clean_state() -> None:
    pointer_only = diag(
        "warning", rule="placeholder", pointer="/greet/name", key="", message="Missing {name}."
    )
    output = markdown.render(make_result([pointer_only], fail_on="warning"))
    assert (
        "| warning | placeholder | fr | locales/fr.json | /greet/name | Missing {name}. |" in output
    )
    assert "**Result:** **FAIL** (fail-on: `warning`)" in output

    clean = markdown.render(make_result(version="1.0.0"))
    assert "**Result:** **PASS** (fail-on: `error`)" in clean
    assert "## Issues\n\nNo active issues.\n" in clean
    assert "_Generated by locale-diff-check 1.0.0._" in clean
    assert "Stale baseline" not in clean
    assert "| Severity | Rule |" not in clean

    root_fallback = markdown.render(
        make_result([diag("error", rule="invalid-value", pointer="", key="")])
    )
    assert (
        f"| error | invalid-value | fr | locales/fr.json | / | {_MISSING_MESSAGE} |"
        in root_fallback
    )


def test_sarif_report_has_driver_metadata_rules_locations_and_properties() -> None:
    fr_file = "locales/fr é file.json"
    missing = diag(
        "error",
        rule="missing",
        file=fr_file,
        pointer="/account/title",
        key="account.title",
        message="Missing translation.",
        line=5,
        column=3,
    )
    placeholder = diag(
        "warning",
        rule="placeholder",
        locale="de",
        file="locales/de.json",
        pointer="/greet",
        key="greet",
        message="Placeholder mismatch: missing {name}.",
    )
    levels = {**DEFAULT_RULES, "missing": "warning"}
    result = make_result([missing, placeholder], version="2.3.4", rule_levels=levels)
    doc = sarif.to_dict(result)
    output = sarif.render(result)
    assert output.endswith("\n")
    assert json.loads(output) == doc
    assert doc["$schema"] == "https://json.schemastore.org/sarif-2.1.0.json"
    assert doc["version"] == "2.1.0"
    runs = doc["runs"]
    assert isinstance(runs, list) and len(runs) == 1
    run = runs[0]
    assert run["automationDetails"] == {"id": "locale-diff-check/"}
    driver = run["tool"]["driver"]
    assert driver["name"] == "locale-diff-check"
    assert driver["version"] == "2.3.4"
    assert driver["semanticVersion"] == "2.3.4"
    assert driver["informationUri"] == PROJECT_URL
    sarif_rules = driver["rules"]
    assert [rule["id"] for rule in sarif_rules] == [rule.id for rule in RULES]
    by_id = {rule["id"]: rule for rule in sarif_rules}
    assert set(by_id) == set(DEFAULT_RULES)
    assert by_id["missing"]["shortDescription"] == {"text": RULES[0].summary}
    assert by_id["missing"]["helpUri"] == f"{PROJECT_URL}/blob/main/docs/rules.md#missing"
    assert by_id["missing"]["defaultConfiguration"]["level"] == "warning"  # rule_levels override
    assert by_id["extra"]["defaultConfiguration"]["level"] == "warning"  # rule default
    assert by_id["placeholder"]["defaultConfiguration"]["level"] == "error"
    assert by_id["untranslated"]["defaultConfiguration"]["level"] == "none"  # off -> none
    assert by_id["missing"]["properties"] == {"tags": ["localization", "i18n"]}

    results = run["results"]
    assert len(results) == 2
    first = results[0]
    assert first["ruleId"] == "missing"
    assert first["level"] == "error"
    assert first["ruleIndex"] == [rule.id for rule in RULES].index("missing")
    assert first["message"] == {"text": "[fr] /account/title: Missing translation."}
    assert first["locations"] == [
        {
            "physicalLocation": {
                "artifactLocation": {"uri": quote(fr_file, safe="/")},
                "region": {"startLine": 5, "startColumn": 3},
            }
        }
    ]
    assert "%20" in first["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert first["properties"] == {
        "locale": "fr",
        "key": "account.title",
        "pointer": "/account/title",
        "file": fr_file,
    }
    second = results[1]
    assert second["ruleId"] == "placeholder"
    assert second["level"] == "warning"
    assert second["ruleIndex"] == [rule.id for rule in RULES].index("placeholder")
    assert second["locations"] == [
        {
            "physicalLocation": {
                "artifactLocation": {"uri": "locales/de.json"},
                "region": {"startLine": 1, "startColumn": 1},
            }
        }
    ]
    assert second["message"]["text"].startswith("[de] /greet: Placeholder mismatch")


def test_sarif_report_always_declares_rules_even_with_no_findings() -> None:
    doc = sarif.to_dict(
        make_result(
            [diag("warning", rule="extra", pointer="", key="")],
            rule_levels={**DEFAULT_RULES, "extra": "off"},
        )
    )
    run = doc["runs"][0]
    assert [rule["id"] for rule in run["tool"]["driver"]["rules"]] == [rule.id for rule in RULES]
    assert run["results"][0]["message"] == {"text": "[fr] /: " + _MISSING_MESSAGE}
    assert run["results"][0]["level"] == "warning"

    clean = sarif.to_dict(make_result())
    assert clean["runs"][0]["results"] == []
    assert len(clean["runs"][0]["tool"]["driver"]["rules"]) == len(RULES)


def test_github_annotations_escape_property_and_data_fields() -> None:
    error = diag(
        "error",
        rule="missing",
        file="locales/fr,CA:100%.json",
        pointer="/greet",
        key="greet",
        message="Missing 100% done\nnext line",
        line=12,
        column=4,
    )
    warning = diag(
        "warning",
        rule="extra",
        locale="de",
        file="locales/de.json",
        pointer="/z",
        key="z",
        message="Extra\r\nline",
        line=7,
        column=None,
    )
    output = github.render(make_result([error, warning]))
    assert output.endswith("\n")
    lines = output.splitlines()
    assert len(lines) == 2
    assert lines[0] == (
        "::error file=locales/fr%2CCA%3A100%25.json,line=12,col=4,"
        "title=locale-diff-check%3A missing (fr)::[fr] /greet: Missing 100%25 done%0Anext line"
    )
    assert lines[1] == (
        "::warning file=locales/de.json,line=7,"
        "title=locale-diff-check%3A extra (de)::[de] /z: Extra%0D%0Aline"
    )


def test_github_annotations_without_position_and_clean_output() -> None:
    no_position = diag(
        "warning", rule="extra", pointer="/new", key="new", message="Unexpected key."
    )
    assert github.render(make_result([no_position])) == (
        "::warning file=locales/fr.json,title=locale-diff-check%3A extra (fr)::"
        "[fr] /new: Unexpected key.\n"
    )
    root_issue = diag("error", pointer="", key="", message="Bad root.")
    assert github.render(make_result([root_issue])) == (
        "::error file=locales/fr.json,title=locale-diff-check%3A missing (fr)::[fr] /: Bad root.\n"
    )
    assert github.render(make_result([no_position], fail_on="never")).startswith("::warning ")
    assert github.render(make_result()) == ""
