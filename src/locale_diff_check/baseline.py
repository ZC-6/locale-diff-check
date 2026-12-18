"""Baseline files: accept existing findings while failing on new ones."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from locale_diff_check.models import Diagnostic


class BaselineError(ValueError):
    """Raised when a baseline file is missing, unreadable or malformed."""


@dataclass(frozen=True, slots=True)
class Baseline:
    """The set of known finding fingerprints."""

    fingerprints: frozenset[str]

    @property
    def count(self) -> int:
        return len(self.fingerprints)


def load_baseline(path: Path) -> Baseline:
    """Load a baseline written by :func:`write_baseline`."""

    if not path.is_file():
        raise BaselineError(
            f"Baseline file not found: {path}. Run with --update-baseline to create it."
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BaselineError(f"Cannot read baseline file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BaselineError(f"Invalid baseline file {path}: root must be a JSON object.")
    version = data.get("schemaVersion")
    if isinstance(version, bool) or version != 1:
        raise BaselineError(
            f"Invalid baseline file {path}: schemaVersion must be 1 (found {version!r})."
        )
    issues = data.get("issues")
    if not isinstance(issues, list):
        raise BaselineError(f"Invalid baseline file {path}: 'issues' must be an array.")
    fingerprints: set[str] = set()
    for index, item in enumerate(issues):
        if not isinstance(item, dict):
            raise BaselineError(f"Invalid baseline file {path}: issues[{index}] must be an object.")
        fingerprint = item.get("fingerprint")
        if not isinstance(fingerprint, str) or not fingerprint:
            raise BaselineError(
                f"Invalid baseline file {path}: issues[{index}].fingerprint must be a string."
            )
        fingerprints.add(fingerprint)
    return Baseline(fingerprints=frozenset(fingerprints))


def write_baseline(path: Path, diagnostics: Iterable[Diagnostic]) -> int:
    """Write all current diagnostics to *path* and return the number of entries."""

    by_fingerprint: dict[str, dict[str, object]] = {}
    for diagnostic in diagnostics:
        issue = diagnostic.issue
        fingerprint = issue.fingerprint()
        by_fingerprint.setdefault(
            fingerprint,
            {
                "fingerprint": fingerprint,
                "rule": issue.rule,
                "severity": diagnostic.severity,
                "locale": issue.locale,
                "file": issue.file,
                "key": issue.key,
                "pointer": issue.pointer,
                "message": issue.message,
            },
        )
    entries = sorted(
        by_fingerprint.values(),
        key=lambda item: (
            str(item["file"]),
            str(item["locale"]),
            str(item["pointer"]),
            str(item["rule"]),
            str(item["message"]),
        ),
    )
    payload = {
        "schemaVersion": 1,
        "tool": "locale-diff-check",
        "issues": entries,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise BaselineError(f"Cannot write baseline file {path}: {exc}") from exc
    return len(entries)


def apply_baseline(
    diagnostics: Sequence[Diagnostic], baseline: Baseline | None
) -> tuple[list[Diagnostic], int, int]:
    """Split diagnostics into active, baselined and stale-baseline counts."""

    if baseline is None:
        return list(diagnostics), 0, 0
    active: list[Diagnostic] = []
    matched: set[str] = set()
    baselined = 0
    for diagnostic in diagnostics:
        fingerprint = diagnostic.issue.fingerprint()
        if fingerprint in baseline.fingerprints:
            baselined += 1
            matched.add(fingerprint)
        else:
            active.append(diagnostic)
    stale = len(baseline.fingerprints - matched)
    return active, baselined, stale
