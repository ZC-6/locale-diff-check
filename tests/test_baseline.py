"""Tests for finding fingerprints, suppression rules and baseline files."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from locale_diff_check.baseline import (
    Baseline,
    BaselineError,
    apply_baseline,
    load_baseline,
    write_baseline,
)
from locale_diff_check.models import Diagnostic, IgnoreRule, Issue


def issue(**overrides: object) -> Issue:
    values: dict[str, object] = {
        "rule": "missing",
        "locale": "fr",
        "file": "locales/fr.json",
        "pointer": "/nav/home",
        "key": "nav.home",
        "message": "Missing translation for a key present in the source catalog.",
    }
    values.update(overrides)
    return Issue(**values)  # type: ignore[arg-type]


def diagnostic(severity: str = "error", **overrides: object) -> Diagnostic:
    return Diagnostic(issue=issue(**overrides), severity=severity)


def test_fingerprint_is_stable_hex_and_covers_the_issue_identity() -> None:
    first = issue()
    second = issue()
    assert first.fingerprint() == second.fingerprint()
    assert len(first.fingerprint()) == 32
    int(first.fingerprint(), 16)
    for change in (
        {"rule": "extra"},
        {"locale": "de"},
        {"file": "locales/de.json"},
        {"pointer": "/nav/about"},
        {"message": "Different wording."},
        {"line": 12},
        {"column": 3},
    ):
        assert issue().fingerprint() != issue(**change).fingerprint(), change
    # ``key`` is a human-readable projection of ``pointer`` and is deliberately
    # not hashed on its own: changing only that display spelling keeps the ID.
    assert issue().fingerprint() == issue(key="nav.about").fingerprint()


def test_fingerprint_is_independent_of_severity() -> None:
    assert diagnostic("error").issue.fingerprint() == diagnostic("warning").issue.fingerprint()
    assert (
        Issue(rule="x", locale="fr", file="fr.json", line=0).fingerprint()
        == Issue(rule="x", locale="fr", file="fr.json", line=None).fingerprint()
    )


def test_ignore_rule_requires_every_specified_field_to_match() -> None:
    item = issue()
    assert IgnoreRule().matches(item)
    assert IgnoreRule(rule="missing").matches(item)
    assert not IgnoreRule(rule="extra").matches(item)
    assert IgnoreRule(locale="f?").matches(item)
    assert not IgnoreRule(locale="de*").matches(item)
    assert IgnoreRule(key="nav.*").matches(item)
    assert not IgnoreRule(key="footer.*").matches(item)
    assert IgnoreRule(file="locales/*.json", key="nav.home").matches(item)
    assert not IgnoreRule(file="other/*.json").matches(item)
    assert not IgnoreRule(
        rule="missing", locale="fr", key="nav.*", file="*.json", reason="ok"
    ).matches(issue(locale="fr-CA"))


def test_write_baseline_round_trip_is_sorted_deduplicated_and_utf8(tmp_path: Path) -> None:
    path = tmp_path / "reports" / "baseline.json"
    diagnostics = [
        diagnostic("warning", pointer="/zeta", key="zeta", message="Déjà traduit ?"),
        diagnostic("error", pointer="/alpha", key="alpha"),
        diagnostic("warning", pointer="/zeta", key="zeta", message="Déjà traduit ?"),
        Diagnostic(
            issue=issue(rule="placeholder", pointer="/alpha", message="Missing {name}."),
            severity="warning",
        ),
    ]
    count = write_baseline(path, diagnostics)
    assert count == 3
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schemaVersion"] == 1
    assert payload["tool"] == "locale-diff-check"
    entries = payload["issues"]
    assert len(entries) == 3
    assert [entry["pointer"] for entry in entries] == ["/alpha", "/alpha", "/zeta"]
    assert entries[0]["rule"] == "missing"
    assert entries[1]["rule"] == "placeholder"
    assert entries[2]["severity"] == "warning"
    assert entries[2]["message"] == "Déjà traduit ?"
    assert set(entries[0]) == {
        "fingerprint",
        "rule",
        "severity",
        "locale",
        "file",
        "key",
        "pointer",
        "message",
    }
    baseline = load_baseline(path)
    assert baseline.count == 3
    assert {entry["fingerprint"] for entry in entries} == set(baseline.fingerprints)
    assert write_baseline(tmp_path / "empty.json", []) == 0
    assert load_baseline(tmp_path / "empty.json").count == 0


def test_load_baseline_accepts_utf8_bom_keeps_only_fingerprints_and_ignores_duplicates(
    tmp_path: Path,
) -> None:
    path = tmp_path / "baseline.json"
    text = json.dumps(
        {"schemaVersion": 1, "issues": [{"fingerprint": "abc"}, {"fingerprint": "abc"}]}
    )
    path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    baseline = load_baseline(path)
    assert baseline == Baseline(frozenset({"abc"}))
    assert baseline.count == 1


@pytest.mark.parametrize(
    ("content", "fragment"),
    [
        ("not json", "Cannot read baseline file"),
        ("[]", "root must be a JSON object"),
        ("{}", "schemaVersion must be 1"),
        ('{"schemaVersion": 2, "issues": []}', "schemaVersion must be 1"),
        ('{"schemaVersion": true, "issues": []}', "schemaVersion must be 1"),
        ('{"schemaVersion": "1", "issues": []}', "schemaVersion must be 1"),
        ('{"schemaVersion": 1}', "'issues' must be an array"),
        ('{"schemaVersion": 1, "issues": {}}', "'issues' must be an array"),
        ('{"schemaVersion": 1, "issues": [1]}', "issues[0] must be an object"),
        ('{"schemaVersion": 1, "issues": [{}]}', "issues[0].fingerprint must be a string"),
        (
            '{"schemaVersion": 1, "issues": [{"fingerprint": ""}]}',
            "issues[0].fingerprint must be a string",
        ),
        (
            '{"schemaVersion": 1, "issues": [{"fingerprint": 3}]}',
            "issues[0].fingerprint must be a string",
        ),
    ],
)
def test_load_baseline_rejects_malformed_files(tmp_path: Path, content: str, fragment: str) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(BaselineError) as caught:
        load_baseline(path)
    assert fragment in str(caught.value)


def test_load_baseline_errors_for_missing_binary_or_directory_files(tmp_path: Path) -> None:
    with pytest.raises(BaselineError, match="Baseline file not found"):
        load_baseline(tmp_path / "nope.json")
    binary = tmp_path / "binary.json"
    binary.write_bytes(b"\xff\xfe")
    with pytest.raises(BaselineError, match="Cannot read baseline file"):
        load_baseline(binary)
    with pytest.raises(BaselineError, match="Baseline file not found"):
        load_baseline(tmp_path)


def test_write_baseline_wraps_io_errors(tmp_path: Path) -> None:
    directory = tmp_path / "as-directory"
    directory.mkdir()
    with pytest.raises(BaselineError, match="Cannot write baseline file"):
        write_baseline(directory, [diagnostic()])


def test_apply_baseline_without_file_keeps_every_diagnostic() -> None:
    items = [diagnostic(), diagnostic("warning", rule="extra", pointer="/extra")]
    active, baselined, stale = apply_baseline(items, None)
    assert active == items
    assert (baselined, stale) == (0, 0)


def test_apply_baseline_suppresses_known_findings_and_reports_stale_entries() -> None:
    known = diagnostic()
    new = diagnostic("warning", rule="placeholder", pointer="/hello", message="Missing {name}.")
    unknown_fingerprint = "f" * 32
    baseline = Baseline(frozenset({known.issue.fingerprint(), unknown_fingerprint}))
    active, baselined, stale = apply_baseline(
        [known, new, Diagnostic(issue=known.issue, severity="warning")], baseline
    )
    assert [item.issue for item in active] == [new.issue]
    assert baselined == 2
    assert stale == 1


def test_all_findings_baselined_produce_no_active_issues() -> None:
    items = [diagnostic(), diagnostic("warning", rule="extra", pointer="/extra")]
    baseline = Baseline(frozenset(item.issue.fingerprint() for item in items))
    active, baselined, stale = apply_baseline(items, baseline)
    assert active == []
    assert (baselined, stale) == (2, 0)
