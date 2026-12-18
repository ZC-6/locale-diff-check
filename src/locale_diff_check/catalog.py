"""Loading and flattening JSON localization catalogs.

Catalogs are flattened into unambiguous JSON Pointers. A leaf is any JSON
string; objects and arrays are containers. Duplicate object keys and empty
containers are reported as findings rather than silently discarded.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from locale_diff_check.models import Issue


class CatalogLoadError(Exception):
    """A fatal, catalog-wide problem (unreadable file, invalid JSON or root)."""

    def __init__(
        self,
        rule: str,
        message: str,
        *,
        line: int | None = None,
        column: int | None = None,
    ) -> None:
        super().__init__(message)
        self.rule = rule
        self.message = message
        self.line = line
        self.column = column


class _Pairs(list):
    """Distinguish JSON objects from JSON arrays while preserving key order."""


class _InvalidConstantError(ValueError):
    pass


def _reject_constant(name: str) -> Any:
    raise _InvalidConstantError(f"Invalid JSON constant {name!r} is not allowed.")


def escape_pointer(segment: str) -> str:
    """Escape one JSON Pointer reference token (RFC 6901)."""

    return segment.replace("~", "~0").replace("/", "~1")


def to_pointer(parts: tuple[str, ...]) -> str:
    """Build a JSON Pointer from path segments (``""`` for the root)."""

    if not parts:
        return ""
    return "/" + "/".join(escape_pointer(part) for part in parts)


def json_type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (list, _Pairs)):
        return "array" if not isinstance(value, _Pairs) else "object"
    return type(value).__name__


@dataclass(frozen=True, slots=True)
class KeyEntry:
    """One flattened translation string."""

    key: str
    pointer: str
    value: str


@dataclass(slots=True)
class Catalog:
    """A loaded catalog and its structure findings."""

    locale: str
    path: Path
    file: str
    entries: dict[str, KeyEntry]
    issues: list[Issue]

    @property
    def invalid_prefixes(self) -> tuple[str, ...]:
        """Pointers of source values that were empty or invalid containers."""

        return tuple(issue.pointer for issue in self.issues if issue.rule == "invalid-value")


def parse_catalog_text(text: str, *, locale: str, file: str, path: Path | None = None) -> Catalog:
    """Parse catalog JSON text. Kept separate from I/O to make testing simple."""

    try:
        data = json.loads(text, object_pairs_hook=_Pairs, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise CatalogLoadError(
            "parse-error", f"Invalid JSON: {exc.msg}", line=exc.lineno, column=exc.colno
        ) from exc
    except _InvalidConstantError as exc:
        raise CatalogLoadError("parse-error", f"Invalid JSON: {exc}") from exc

    if not isinstance(data, _Pairs):
        raise CatalogLoadError(
            "invalid-value",
            f"Catalog root must be a JSON object, found {json_type_name(data)}.",
        )

    entries: dict[str, KeyEntry] = {}
    issues: list[Issue] = []

    def add(rule: str, pointer: str, key: str, message: str) -> None:
        issues.append(
            Issue(rule=rule, locale=locale, file=file, pointer=pointer, key=key, message=message)
        )

    def flatten(node: Any, parts: tuple[str, ...], key_parts: tuple[str, ...]) -> None:
        pointer = to_pointer(parts)
        key = ".".join(key_parts)
        if isinstance(node, _Pairs):
            unique: dict[str, Any] = {}
            for raw_key, value in node:
                if raw_key in unique:
                    duplicate_pointer = to_pointer((*parts, raw_key))
                    duplicate_key = ".".join((*key_parts, raw_key))
                    add(
                        "duplicate-key",
                        duplicate_pointer,
                        duplicate_key,
                        f"Duplicate key {raw_key!r} in the same object (the last value wins).",
                    )
                unique[raw_key] = value
            if not unique:
                add(
                    "invalid-value",
                    pointer,
                    key,
                    "Empty object is not a valid translation container.",
                )
                return
            for child_key, child in unique.items():
                flatten(child, (*parts, child_key), (*key_parts, child_key))
        elif isinstance(node, list):
            if not node:
                add(
                    "invalid-value",
                    pointer,
                    key,
                    "Empty array is not a valid translation container.",
                )
                return
            for index, child in enumerate(node):
                index_text = str(index)
                flatten(child, (*parts, index_text), (*key_parts, index_text))
        elif isinstance(node, str):
            entries[pointer] = KeyEntry(key=key, pointer=pointer, value=node)
        else:
            add(
                "invalid-value",
                pointer,
                key,
                f"Expected a translation string, found {json_type_name(node)}.",
            )

    flatten(data, (), ())
    return Catalog(
        locale=locale,
        path=path if path is not None else Path(file),
        file=file,
        entries=entries,
        issues=issues,
    )


def load_catalog(path: Path, *, locale: str, file: str) -> Catalog:
    """Read *path* as UTF-8 JSON and flatten it."""

    try:
        raw = path.read_bytes()
    except OSError as exc:
        reason = exc.strerror or str(exc)
        raise CatalogLoadError("parse-error", f"Could not read catalog: {reason}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CatalogLoadError("parse-error", f"Catalog is not valid UTF-8: {exc.reason}.") from exc
    return parse_catalog_text(text, locale=locale, file=file, path=path)
