"""Tests for the ICU MessageFormat subset parser."""

from __future__ import annotations

import pytest

from locale_diff_check.icu import (
    ATTEMPT,
    IcuAnalysis,
    IcuArgument,
    IcuProblem,
    analyze_icu,
    compare_icu_arguments,
    format_problem,
)


def labels(analysis: IcuAnalysis) -> set[str]:
    return {argument.label for argument in analysis.arguments}


def error_message(text: str) -> str:
    analysis = analyze_icu(text)
    assert analysis.attempted is True
    assert len(analysis.errors) == 1, analysis
    return analysis.errors[0].message


def compare(source: str, target: str) -> str | None:
    left, right = analyze_icu(source), analyze_icu(target)
    assert not left.errors and not right.errors
    return compare_icu_arguments(left, right)


def test_plain_text_and_plain_braces_do_not_attempt_icu() -> None:
    for text in ("Hello world", "{name}", "{{count}} unread", "{0} of {1}", "100% ready"):
        analysis = analyze_icu(text)
        assert analysis.attempted is False
        assert analysis.errors == ()
    assert analyze_icu("Hello world") == IcuAnalysis()
    assert labels(analyze_icu("{name}")) == {"name"}
    assert all(argument.kind == "simple" for argument in analyze_icu("{0} of {1}").arguments)
    assert analyze_icu("{{count}} unread").arguments == ()
    assert ATTEMPT.search("You have {count, plural, one {x} other {y}}")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("You have {count, number} items", [("count", "number")]),
        ("Due on {date, date}", [("date", "date")]),
        ("At {when, time, short}", [("when", "time")]),
        ("Price: {price, number, currency}", [("price", "number")]),
        ("Pattern: {d, date, ::yyyyMMdd}", [("d", "date")]),
        ("Nested {outer, custom, style-with-dashes}", [("outer", "custom")]),
        ("Spaces  {n,   number   }", [("n", "number")]),
    ],
)
def test_opaque_and_simple_arguments(text: str, expected: list[tuple[str, str]]) -> None:
    analysis = analyze_icu(text)
    assert analysis.attempted is True
    assert analysis.errors == ()
    assert [(argument.name, argument.kind) for argument in analysis.arguments] == expected


def test_icu_argument_labels() -> None:
    assert IcuArgument("name", "simple").label == "name"
    assert IcuArgument("count", "plural").label == "count (plural)"
    assert IcuArgument("d", "date").label == "d (date)"


def test_plural_with_required_selectors_and_hash_text_is_valid() -> None:
    text = "You have {count, plural, one {# new note} other {# new notes}} to review."
    analysis = analyze_icu(text)
    assert analysis.attempted is True
    assert analysis.errors == ()
    assert labels(analysis) == {"count (plural)"}


def test_plural_accepts_explicit_zero_and_offset_first() -> None:
    for text in (
        "{count, plural, =0 {No notes} one {# note} other {# notes}}",
        "{count, plural, offset:1 =0 {Nobody} =1 {You} one {You and # other} other {You and # others}}",
        "{count, selectordinal, one {#st} two {#nd} few {#rd} other {#th}}",
        "{count, plural, offset:2 other {# items}}",
    ):
        analysis = analyze_icu(text)
        assert analysis.errors == (), text
        assert labels(analysis) == {
            "count (selectordinal)" if "selectordinal" in text else "count (plural)"
        }


def test_select_accepts_arbitrary_selector_names() -> None:
    text = "{gender, select, female {She liked it} male {He liked it} other {They liked it}}"
    analysis = analyze_icu(text)
    assert analysis.errors == ()
    assert labels(analysis) == {"gender (select)"}


def test_nested_plural_inside_select_is_parsed_and_arguments_collected() -> None:
    text = (
        "{gender, select, female {{count, plural, one {She has # note} other {She has # notes}}} "
        "other {{count, plural, one {They have # note} other {They have # notes}}}}"
    )
    analysis = analyze_icu(text)
    assert analysis.errors == ()
    assert labels(analysis) == {"count (plural)", "gender (select)"}
    assert text.count("#") == 4


def test_simple_argument_inside_branch_is_collected() -> None:
    analysis = analyze_icu("{n, plural, one {{name} has # item} other {{name} has # items}}")
    assert analysis.errors == ()
    assert labels(analysis) == {"n (plural)", "name"}


def test_apostrophe_escaping_and_quoted_braces_are_accepted() -> None:
    for text in (
        "It's {n, number}",
        "It''s {n, number}",
        "Use '{' and '}' literally around {n, number}.",
        "'{not an argument}' then {n, number}",
        "Literal '#' inside {n, plural, one {'#' item} other {'#' items}}",
        "Quoted '' inside {n, number}",
    ):
        analysis = analyze_icu(text)
        assert analysis.errors == (), text


def test_quoted_double_apostrophe_is_literal_not_an_escaped_block() -> None:
    analysis = analyze_icu("''{x}'' then {n, number}")
    assert analysis.errors == ()
    assert labels(analysis) == {"n (number)", "x"}


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        (
            "{n, plural, one {# note}}",
            "plural argument 'n' is missing the required 'other' selector.",
        ),
        ("{n, select, a {x}}", "select argument 'n' is missing the required 'other' selector."),
        (
            "{n, selectordinal, one {#st}}",
            "selectordinal argument 'n' is missing the required 'other' selector.",
        ),
        (
            "{n, plural, one {a} one {b} other {c}}",
            "Duplicate selector 'one' in plural argument 'n'.",
        ),
        (
            "{n, select, a {x} b {y} a {z} other {w}}",
            "Duplicate selector 'a' in select argument 'n'.",
        ),
        ("{n, plural, }", "plural argument 'n' has no selectors."),
        ("{n, select, }", "select argument 'n' has no selectors."),
        ("{n, plural one {x} other {y}}", "Expected ',' after type 'plural' for 'n'."),
        ("{n, select, offset:1 other {x}}", "The 'offset:' option is not valid for select."),
        ("{n, plural, one {x} offset:1 other {y}}", "The 'offset:' option must come first."),
        ("{n, plural, offset:1 offset:2 other {x}}", "The 'offset:' option must come first."),
        ("{n, plural, offset:abc other {x}}", "Invalid plural offset 'abc'."),
        ("{n, plural, offset:-1 other {x}}", "Invalid plural offset '-1'."),
        (
            "{n, plural, one x other {y}}",
            "Expected '{' after selector 'one' in plural argument 'n'.",
        ),
        ("{n, plural, one {x} other {y}", "Unterminated plural argument 'n': expected '}'."),
        (
            "{n, plural, one {x other {y}",
            "Unterminated message: expected '}' before end of string.",
        ),
        ("{n, number}} trailing", "Unmatched '}' in message."),
        ("{n, number", "Unterminated argument 'n': expected '}'."),
        ("{n, number,}", "Expected a style after ',' for 'n'."),
        ("{n, number, {x}}", "Unexpected '{' in style for 'n'."),
        ("{good, number} and {n, }", "Expected an argument type for 'n'."),
        ("{n", "not attempted"),
        (
            "{n, plural, one {x} other {y} extra}",
            "Expected '{' after selector 'extra' in plural argument 'n'.",
        ),
        ("It is '{ and {n, number}", "Unterminated quoted literal in message."),
    ],
)
def test_invalid_icu_messages_report_a_single_helpful_error(text: str, fragment: str) -> None:
    if fragment == "not attempted":
        assert analyze_icu(text).attempted is False
        return
    assert error_message(text) == fragment


def test_error_positions_are_within_text_and_problems_are_immutable() -> None:
    for text in (
        "{n, plural, one {x}}",
        "{n, number",
        "{n, plural, one {x} other {y}",
        "It is '{ and {n, number}",
    ):
        analysis = analyze_icu(text)
        assert len(analysis.errors) == 1
        problem = analysis.errors[0]
        assert 0 <= problem.position <= len(text)
        assert isinstance(problem, IcuProblem)
    problem = IcuProblem("Boom", 5)
    with pytest.raises(AttributeError):
        problem.message = "changed"  # type: ignore[misc]


def test_format_problem_reports_one_based_line_and_column() -> None:
    assert format_problem(IcuProblem("Boom", 0), "abc") == "Boom (line 1, column 1)"
    assert format_problem(IcuProblem("Boom", 5), "ab\ncdef") == "Boom (line 2, column 3)"
    assert format_problem(IcuProblem("Boom", 3), "ab\ncde") == "Boom (line 2, column 1)"
    assert format_problem(IcuProblem("Boom", 6), "a\nb\nc\ndef") == "Boom (line 4, column 1)"
    assert format_problem(IcuProblem("Boom", 9), "a\nb\nc\ndef") == "Boom (line 4, column 4)"


def test_argument_parity_ignores_selector_copy_language_and_whitespace() -> None:
    source = "You have {count, plural, one {# new note} other {# new notes}} for {user}."
    target = (
        "Vous avez {count, plural, one {# nouvelle note} other {# nouvelles notes}} pour {user}."
    )
    assert compare(source, target) is None
    assert compare("{n,plural,one{x}other{y}}", "{n, plural, other {beaucoup}}") is None
    assert compare("Hi { name } on {date, date, short}", "Salut {name} le {date, date}") is None


def test_argument_parity_reports_missing_unexpected_and_kind_changes() -> None:
    assert compare("Hello {name}", "Bonjour {name}") is None
    assert compare("Hi {name}", "Bonjour") == "ICU argument mismatch: missing name."
    assert compare("Hi {name}", "Bonjour {nom}") == (
        "ICU argument mismatch: missing name; unexpected nom."
    )
    assert compare("You have {count, number} notes", "Tu as {count, plural, other {#}} notes") == (
        "ICU argument mismatch: missing count (number); unexpected count (plural)."
    )
    assert compare("At {when, time}", "À {when, date}") == (
        "ICU argument mismatch: missing when (time); unexpected when (date)."
    )


def test_argument_parity_detects_missing_typed_argument_when_target_drops_icu() -> None:
    source = analyze_icu("You have {count, plural, one {# item} other {# items}} for {user}.")
    target = analyze_icu("Vous avez {user}.")
    assert target.attempted is False
    assert compare_icu_arguments(source, target) == (
        "ICU argument mismatch: missing count (plural)."
    )


def test_plain_simple_arguments_are_collected_without_attempting_typed_parsing() -> None:
    plain = analyze_icu("Hello {name}")
    assert plain.attempted is False
    assert plain.arguments == (IcuArgument("name", "simple"),)
    assert compare("Hi {name}", "Bonjour") == "ICU argument mismatch: missing name."
    assert compare("Hi {name}", "Bonjour {name}") is None
    # Once one typed argument triggers parsing, neighbouring simple arguments are collected.
    analysis = analyze_icu("Hello {name}, you have {count, number} notes")
    assert labels(analysis) == {"count (number)", "name"}
