"""Tests for brace and printf placeholder parity."""

from __future__ import annotations

import pytest

from locale_diff_check.placeholders import (
    PlaceholderToken,
    compare_placeholders,
    extract_placeholders,
)


def labels(tokens: tuple[PlaceholderToken, ...]) -> list[str]:
    return [token.label for token in tokens]


def compare(source: str, target: str, *, include_single: bool = True) -> str | None:
    return compare_placeholders(
        extract_placeholders(source, include_single=include_single),
        extract_placeholders(target, include_single=include_single),
    )


def test_set_parity_ignores_reordering_and_duplicate_uses() -> None:
    assert (
        compare("Hello {name}, you have {count} messages.", "Vous avez {count} messages, {name}.")
        is None
    )
    assert compare("Hi {name}, bye {name}", "Salut {name}") is None


def test_missing_and_unexpected_single_placeholders() -> None:
    assert compare("Hello {name}", "Bonjour") == "Placeholder mismatch: missing {name}."
    assert compare("Hello", "Bonjour {nom}") == "Placeholder mismatch: unexpected {nom}."
    assert (
        compare("Hello {first} {last}", "Bonjour {prenom}")
        == "Placeholder mismatch: missing {first}, {last}; unexpected {prenom}."
    )
    assert compare("Hi {name}", "Salut {name} !") is None


def test_single_brace_accepts_identifiers_dotted_names_and_indices() -> None:
    tokens = extract_placeholders("A {user.name} B {0} C {_private} D {  spaced  }")
    assert labels(tokens) == ["{user.name}", "{0}", "{_private}", "{spaced}"]
    assert [token.style for token in tokens] == ["single"] * 4
    assert compare("{user.name}", "{user.name}") is None
    assert compare("{0} of {1}", "{1} sur {0}") is None


def test_double_braces_are_a_distinct_family_not_two_single_braces() -> None:
    tokens = extract_placeholders("You have {{ count }} new messages and {{user.name}}.")
    assert tokens == (
        PlaceholderToken("double", "double:count", "{{count}}"),
        PlaceholderToken("double", "double:user.name", "{{user.name}}"),
    )
    assert compare("{{count}} items", "{{total}} items") == (
        "Placeholder mismatch: missing {{count}}; unexpected {{total}}."
    )
    assert compare("Hi {name}", "Salut {{name}}") == (
        "Placeholder mismatch: missing {name}; unexpected {{name}}."
    )
    assert compare("{{ count }}", "{{count}}") is None


def test_include_single_false_skips_icu_braces_but_keeps_other_families() -> None:
    assert compare("Hello {name}", "Bonjour", include_single=False) is None
    assert compare("{{count}} / {name}", "{{count}}", include_single=False) is None
    assert compare("{{count}} and {{name}}", "{{count}}", include_single=False) == (
        "Placeholder mismatch: missing {{name}}."
    )
    assert compare("%(user)s {name}", "%(user)s", include_single=False) is None
    assert (
        compare(
            "{name, plural, one {one} other {many}}",
            "{count, plural, other {x}}",
            include_single=False,
        )
        is None
    )


def test_named_printf_normalises_width_and_requires_the_same_conversion() -> None:
    source = extract_placeholders("Total for %(user)s: %(count)02d files")
    assert labels(source) == ["%(user)s", "%(count)d"]
    assert [token.key for token in source] == ["printf-named:user:s", "printf-named:count:d"]
    assert compare("Hi %(user)s, you are %(age)03d", "Bonjour %(user)s, tu as %(age)d ans") is None
    assert compare("Hello %(user)s", "Bonjour %(utilisateur)s") == (
        "Placeholder mismatch: missing %(user)s; unexpected %(utilisateur)s."
    )
    assert compare("Total: %(count)d", "Total : %(count)s") == (
        "Placeholder mismatch: missing %(count)d; unexpected %(count)s."
    )


def test_indexed_printf_arguments_can_be_reordered_but_conversions_must_match() -> None:
    assert compare("%1$s has %2$d notes", "%2$d notes pour %1$s") is None
    assert compare("%1$s has %2$d notes", "%1$s a %2$s notes") == (
        "Placeholder mismatch: missing %2$d; unexpected %2$s."
    )
    assert labels(extract_placeholders("%1$s %2$d %1$s")) == ["%1$s", "%2$d", "%1$s"]


def test_sequential_printf_arguments_carry_their_position_and_conversion() -> None:
    tokens = extract_placeholders("Hello %s, you have %d notes (%.2f%%)")
    assert labels(tokens) == ["%s (position 1)", "%d (position 2)", "%f (position 3)"]
    assert [token.key for token in tokens] == [
        "printf-positional:1:s",
        "printf-positional:2:d",
        "printf-positional:3:f",
    ]
    assert compare("%s has %d", "Il y a %d pour %s") is not None
    message = compare("%s has %d", "%d pour %s")
    assert message is not None
    assert "missing" in message and "unexpected" in message
    assert "%s (position 1)" in message and "%d (position 2)" in message
    assert compare("%s %d %d", "%s %d %d") is None
    assert (
        compare("%s", "%d")
        == "Placeholder mismatch: missing %s (position 1); unexpected %d (position 1)."
    )


def test_star_width_changes_argument_key() -> None:
    source = extract_placeholders("%*s")
    target = extract_placeholders("%s")
    assert source[0].key == "printf-positional:1:s|star"
    assert target[0].key == "printf-positional:1:s"
    assert compare_placeholders(source, target) is not None


def test_percent_literals_and_plain_percent_text_are_not_placeholders() -> None:
    assert extract_placeholders("100%% done") == ()
    assert extract_placeholders("100% sure") == ()
    assert extract_placeholders("50% off") == ()
    assert extract_placeholders("% complete") == ()
    assert compare("100%% ready, %s left", "Prêt à 100%%, reste %s") is None
    assert compare("100%% ready for %s", "Prêt pour %s") is None
    tokens = extract_placeholders("100%% ready for %s")
    assert labels(tokens) == ["%s (position 1)"]


def test_styles_are_not_interchangeable() -> None:
    assert compare("Hello {name}", "Hello %(name)s") == (
        "Placeholder mismatch: missing {name}; unexpected %(name)s."
    )
    assert compare("Hi {name}", "Hi {{name}}") == (
        "Placeholder mismatch: missing {name}; unexpected {{name}}."
    )


def test_mixed_families_are_compared_together() -> None:
    source = "{{title}} by {author}: %s / %(total)03d / %1$s"
    target = "%(total)d — %1$s — %s — {author} — {{title}}"
    assert compare(source, target) is None
    assert "missing {{title}}" in (compare(source, "by {author}: %s / %(total)d / %1$s") or "")


def test_compare_empty_token_sets() -> None:
    assert compare_placeholders((), ()) is None
    assert compare_placeholders((), extract_placeholders("{x}")) == (
        "Placeholder mismatch: unexpected {x}."
    )


@pytest.mark.parametrize("text", ["%", "%1$", "%(name)", "{unclosed", "{{unclosed", "{}", "{ }"])
def test_malformed_looking_braces_and_percents_are_ignored(text: str) -> None:
    assert extract_placeholders(text) == ()
