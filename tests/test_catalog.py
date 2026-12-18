"""Tests for JSON catalog loading, flattening and structural validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from locale_diff_check.catalog import (
    CatalogLoadError,
    escape_pointer,
    json_type_name,
    load_catalog,
    parse_catalog_text,
    to_pointer,
)


def parse(data: object):
    return parse_catalog_text(json.dumps(data, ensure_ascii=False), locale="en", file="en.json")


def test_flatten_nested_objects_and_arrays_in_document_order() -> None:
    catalog = parse(
        {
            "app": {"title": "Demo", "menu": ["Home", "Help"]},
            "count": "42",
            "features": [{"name": "Search"}],
        }
    )
    assert catalog.issues == []
    assert list(catalog.entries) == [
        "/app/title",
        "/app/menu/0",
        "/app/menu/1",
        "/count",
        "/features/0/name",
    ]
    assert catalog.entries["/app/title"].key == "app.title"
    assert catalog.entries["/app/menu/1"].key == "app.menu.1"
    assert catalog.entries["/app/menu/1"].value == "Help"
    assert catalog.entries["/features/0/name"].pointer == "/features/0/name"
    assert catalog.locale == "en" and catalog.file == "en.json"


def test_pointer_escaping_follows_rfc6901() -> None:
    catalog = parse({"a/b~c": "slash", "nested": {"~key": {"a/b": "v"}}})
    assert catalog.issues == []
    assert catalog.entries["/a~1b~0c"].key == "a/b~c"
    assert catalog.entries["/nested/~0key/a~1b"].key == "nested.~key.a/b"
    assert catalog.entries["/nested/~0key/a~1b"].value == "v"
    assert escape_pointer("x/y~z") == "x~1y~0z"
    assert to_pointer(()) == ""
    assert to_pointer(("a/b", "x~y")) == "/a~1b/x~0y"


def test_unicode_keys_and_values_roundtrip() -> None:
    catalog = parse({"挨拶": "こんにちは 🌊", "ключ": "значение"})
    assert catalog.issues == []
    assert catalog.entries["/挨拶"].value == "こんにちは 🌊"
    assert catalog.entries["/ключ"].key == "ключ"


@pytest.mark.parametrize(
    ("value", "kind", "message"),
    [
        (123, "number", "Expected a translation string, found number."),
        (1.5, "number", "Expected a translation string, found number."),
        (True, "boolean", "Expected a translation string, found boolean."),
        (None, "null", "Expected a translation string, found null."),
        ({}, "object", "Empty object is not a valid translation container."),
        ([], "array", "Empty array is not a valid translation container."),
    ],
)
def test_invalid_leaf_values_are_reported_without_becoming_entries(
    value: object, kind: str, message: str
) -> None:
    catalog = parse({"bad": value, "good": "ok"})
    assert list(catalog.entries) == ["/good"]
    assert len(catalog.issues) == 1
    issue = catalog.issues[0]
    assert issue.rule == "invalid-value"
    assert issue.pointer == "/bad" and issue.key == "bad"
    assert issue.locale == "en" and issue.file == "en.json"
    assert issue.message == message


def test_nested_invalid_value_has_full_pointer_and_key() -> None:
    catalog = parse({"a": {"b": [{"c": 3}]}})
    assert list(catalog.entries) == []
    issue = catalog.issues[0]
    assert issue.rule == "invalid-value"
    assert issue.pointer == "/a/b/0/c"
    assert issue.key == "a.b.0.c"
    assert issue.message == "Expected a translation string, found number."


def test_invalid_prefixes_include_only_invalid_value_issues() -> None:
    catalog = parse_catalog_text(
        '{"bad": {"empty": {}}, "also": [], "str": "ok", "str": "duplicate"}',
        locale="en",
        file="en.json",
    )
    assert catalog.invalid_prefixes == ("/bad/empty", "/also")
    assert catalog.entries["/str"].value == "duplicate"
    assert sorted(issue.rule for issue in catalog.issues) == [
        "duplicate-key",
        "invalid-value",
        "invalid-value",
    ]


def test_duplicate_keys_report_each_occurrence_and_last_value_wins() -> None:
    catalog = parse_catalog_text(
        '{"a": "one", "a": "two", "b": {"x": "1", "x": "2", "y": "3"}}',
        locale="en",
        file="en.json",
    )
    assert [issue.rule for issue in catalog.issues] == ["duplicate-key", "duplicate-key"]
    first, second = catalog.issues
    assert (first.pointer, first.key) == ("/a", "a")
    assert first.message == "Duplicate key 'a' in the same object (the last value wins)."
    assert (second.pointer, second.key) == ("/b/x", "b.x")
    assert catalog.entries["/a"].value == "two"
    assert catalog.entries["/b/x"].value == "2"
    assert catalog.entries["/b/y"].value == "3"


def test_empty_object_and_array_remain_invalid_even_with_duplicates() -> None:
    catalog = parse({"empty": {}, "empty2": {}})
    assert catalog.invalid_prefixes == ("/empty", "/empty2")
    assert len(catalog.entries) == 0


def test_valid_root_object_loads() -> None:
    catalog = parse({"ok": "value"})
    assert list(catalog.entries) == ["/ok"]


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("[]", "array"),
        ('["one"]', "array"),
        ('"hello"', "string"),
        ("42", "number"),
        ("3.14", "number"),
        ("true", "boolean"),
        ("null", "null"),
    ],
)
def test_non_object_root_raises_catalog_load_error(text: str, kind: str) -> None:
    with pytest.raises(CatalogLoadError) as caught:
        parse_catalog_text(text, locale="en", file="en.json")
    assert caught.value.rule == "invalid-value"
    assert caught.value.line is None and caught.value.column is None
    assert caught.value.message == f"Catalog root must be a JSON object, found {kind}."


def test_empty_root_object_produces_invalid_value_but_loads() -> None:
    catalog = parse({})
    assert catalog.entries == {}
    assert len(catalog.issues) == 1
    assert catalog.issues[0].rule == "invalid-value"
    assert catalog.issues[0].pointer == ""
    assert catalog.issues[0].key == ""
    assert catalog.issues[0].message == "Empty object is not a valid translation container."


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_standard_json_constants_are_rejected(constant: str) -> None:
    with pytest.raises(CatalogLoadError) as caught:
        parse_catalog_text('{"n": ' + constant + "}", locale="en", file="en.json")
    assert caught.value.rule == "parse-error"
    assert (
        caught.value.message == f"Invalid JSON: Invalid JSON constant {constant!r} is not allowed."
    )
    assert caught.value.line is None and caught.value.column is None


def test_syntax_error_reports_line_and_column() -> None:
    with pytest.raises(CatalogLoadError) as caught:
        parse_catalog_text('{\n  "a": "ok",\n  "b": }', locale="nl", file="nl.json")
    assert caught.value.rule == "parse-error"
    assert caught.value.message.startswith("Invalid JSON: ")
    assert caught.value.line == 3
    assert isinstance(caught.value.column, int) and caught.value.column >= 1


def test_trailing_comma_and_comments_are_not_json() -> None:
    for text in ('{"a": "b",}', '{"a": "b" // comment\n}', "'single quoted'"):
        with pytest.raises(CatalogLoadError) as caught:
            parse_catalog_text(text, locale="en", file="en.json")
        assert caught.value.rule == "parse-error"


def test_load_catalog_accepts_utf8_bom_and_stores_path(tmp_path: Path) -> None:
    path = tmp_path / "fr.json"
    path.write_bytes(b'\xef\xbb\xbf{"hello": "bonjour"}')
    catalog = load_catalog(path, locale="fr", file="locales/fr.json")
    assert catalog.locale == "fr" and catalog.file == "locales/fr.json"
    assert catalog.path == path
    assert catalog.entries["/hello"].value == "bonjour"


def test_load_catalog_reports_invalid_utf8(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_bytes(b'{"hello": "\xff"}')
    with pytest.raises(CatalogLoadError) as caught:
        load_catalog(path, locale="xx", file="broken.json")
    assert caught.value.rule == "parse-error"
    assert caught.value.message.startswith("Catalog is not valid UTF-8: ")


def test_load_catalog_reports_unreadable_file(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    with pytest.raises(CatalogLoadError) as caught:
        load_catalog(missing, locale="en", file="missing.json")
    assert caught.value.rule == "parse-error"
    assert caught.value.message.startswith("Could not read catalog: ")


def test_parse_defaults_path_to_file_and_ignores_order_of_identical_strings() -> None:
    catalog = parse_catalog_text('{"a": "same", "b": "same"}', locale="en", file="en.json")
    assert catalog.path == Path("en.json")
    assert [entry.value for entry in catalog.entries.values()] == ["same", "same"]


def test_json_type_names() -> None:
    assert json_type_name(None) == "null"
    assert json_type_name(True) == "boolean"
    assert json_type_name(1) == "number"
    assert json_type_name("x") == "string"
    assert json_type_name([]) == "array"
