"""Tests for inline HTML markup parity checks."""

from __future__ import annotations

from locale_diff_check.markup import compare_markup, extract_markup_tokens


def test_plain_text_and_entities_have_no_markup_tokens() -> None:
    assert extract_markup_tokens("Just some 'plain' text &amp; entities") == ()
    assert compare_markup("Plain &amp; simple", "Simple etamp; traduit") is None


def test_start_end_and_self_closing_tags_are_canonicalised() -> None:
    assert extract_markup_tokens("<b>Hello</b>") == ("<b>", "</b>")
    assert extract_markup_tokens("Line one<br>Line two<br/>Line three<BR />") == (
        "<br>",
        "<br>",
        "<br>",
    )
    assert compare_markup("Ready<br>now", "Prêt<br/>maintenant") is None
    assert extract_markup_tokens('<img src="logo.png" alt="logo">') == ("<img alt src>",)


def test_attribute_values_are_ignored_but_attribute_names_and_order_are_normalised() -> None:
    source = '<a target="_blank" href="/docs" class="primary">Read the docs</a>'
    target = '<a class="lien" href="/fr/docs" target="_top">Lire la documentation</a>'
    assert extract_markup_tokens(source) == ("<a class href target>", "</a>")
    assert compare_markup(source, target) is None
    assert extract_markup_tokens('<B CLASS="x">Hi</B>') == extract_markup_tokens(
        '<b class="y">Salut</b>'
    )


def test_tag_order_is_not_compared_but_multiplicity_is() -> None:
    assert (
        compare_markup(
            "Use <b>bold</b> and <i>italic</i>", "Utilisez <i>italique</i> et <b>gras</b>"
        )
        is None
    )
    message = compare_markup(
        "Use <b>bold</b> and <i>italic</i>", "Utilisez <b>gras</b> et <b>italique</b>"
    )
    assert message == "HTML markup differs from source: missing </i>, <i>; unexpected </b>, <b>."
    assert (
        compare_markup("<b><b>x</b></b>", "<b>y</b>")
        == "HTML markup differs from source: missing </b>, <b>."
    )
    assert (
        compare_markup("<b><b><b>x</b></b></b>", "<b>y</b>")
        == "HTML markup differs from source: missing 2x </b>, 2x <b>."
    )


def test_missing_closing_tag_is_reported() -> None:
    assert (
        compare_markup("<b>Hello</b>", "<b>Bonjour")
        == "HTML markup differs from source: missing </b>."
    )
    assert (
        compare_markup("Hello", "<b>Bonjour</b>")
        == "HTML markup differs from source: unexpected </b>, <b>."
    )


def test_attributes_added_or_removed_are_reported() -> None:
    message = compare_markup('<a href="/help" title="Help">Help</a>', "<a>Salut</a>")
    assert message == "HTML markup differs from source: missing <a href title>; unexpected <a>."
    reversed_message = compare_markup("<span>Help</span>", '<strong class="x">Aide</strong>')
    assert (
        reversed_message
        == "HTML markup differs from source: missing </span>, <span>; unexpected </strong>, <strong class>."
    )


def test_braces_inside_attributes_still_allow_placeholder_detection_elsewhere() -> None:
    text = '<a href="/users/{id}" title="Profile of {name}">{name}</a>'
    assert extract_markup_tokens(text) == ("<a href title>", "</a>")
    assert compare_markup(
        '<a href="/u/{id}">Open</a>', '<a title="Titre" href="/f/{id}">Ouvrir</a>'
    ) == ("HTML markup differs from source: missing <a href>; unexpected <a href title>.")


def test_comments_declarations_and_doctype_do_not_count_as_markup() -> None:
    assert extract_markup_tokens("<!DOCTYPE html><!-- note -->Hello") == ()
    assert extract_markup_tokens("before<!-- <b>hidden</b> -->after") == ()
