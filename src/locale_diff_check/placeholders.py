"""Interpolation placeholder extraction and parity comparison.

Three families of placeholders are recognised:

* single braces:        ``{name}``, ``{0}``
* double braces:        ``{{name}}``, ``{{ user.name }}``
* printf:               ``%s``, ``%02d``, ``%1$s``, ``%(count)d``

Braces and printf are two different template languages in the same message.
Tokens are therefore tagged with their family. Comparison is set-based for
named placeholders; positional printf arguments additionally carry their
position, so reordering ``%s %d`` into ``%d %s`` is reported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SINGLE_BRACE = re.compile(r"(?<!\{)\{\s*([A-Za-z_][A-Za-z0-9_.]*|[0-9]+)\s*\}(?!\})")
DOUBLE_BRACE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_.]*|[0-9]+)\s*\}\}")
# A pragmatic subset of the C printf conversion grammar. The space flag is
# deliberately omitted: "100% sure" must not be read as a "% s" placeholder.
PRINTF = re.compile(
    r"%(?:(?P<name>\([^)]+\))|(?P<index>[0-9]+)\$)?"
    r"(?P<flags>[-+0#']*)"
    r"(?P<width>[0-9]+|\*)?"
    r"(?:\.(?P<precision>[0-9]+|\*))?"
    r"(?P<length>hh|h|ll|l|L|z|j|t)?"
    r"(?P<conversion>[diouxXeEfFgGcspa%])"
)


@dataclass(frozen=True, slots=True)
class PlaceholderToken:
    """One interpolation token; ``key`` is what comparison uses."""

    style: str
    key: str
    label: str


def _mask(match: re.Match[str]) -> str:
    return "\x00" * len(match.group(0))


def extract_placeholders(text: str, *, include_single: bool = True) -> tuple[PlaceholderToken, ...]:
    """Extract placeholders in occurrence order.

    Set ``include_single=False`` when the text uses ICU MessageFormat: ICU
    arguments are validated by :mod:`locale_diff_check.icu` instead, avoiding
    duplicate diagnostics for the same ``{name}`` token.
    """

    tokens: list[PlaceholderToken] = []
    remaining = text

    def collect_double(match: re.Match[str]) -> str:
        name = match.group(1)
        tokens.append(PlaceholderToken("double", f"double:{name}", "{{" + name + "}}"))
        return _mask(match)

    remaining = DOUBLE_BRACE.sub(collect_double, remaining)

    sequential = 0

    def collect_printf(match: re.Match[str]) -> str:
        nonlocal sequential
        conversion = match.group("conversion")
        if conversion == "%":
            return _mask(match)
        raw_name = match.group("name")
        index = match.group("index")
        stars = int(match.group("width") == "*") + int(match.group("precision") == "*")
        star_suffix = "|star" * stars
        if raw_name is not None:
            name = raw_name[1:-1].strip()
            if not name:
                return _mask(match)
            tokens.append(
                PlaceholderToken(
                    "printf-named",
                    f"printf-named:{name}:{conversion}{star_suffix}",
                    f"%({name}){conversion}",
                )
            )
        elif index is not None:
            tokens.append(
                PlaceholderToken(
                    "printf-indexed",
                    f"printf-indexed:{index}:{conversion}{star_suffix}",
                    f"%{index}${conversion}",
                )
            )
        else:
            sequential += 1
            tokens.append(
                PlaceholderToken(
                    "printf-positional",
                    f"printf-positional:{sequential}:{conversion}{star_suffix}",
                    f"%{conversion} (position {sequential})",
                )
            )
        return _mask(match)

    remaining = PRINTF.sub(collect_printf, remaining)

    if include_single:

        def collect_single(match: re.Match[str]) -> str:
            name = match.group(1)
            tokens.append(PlaceholderToken("single", f"single:{name}", "{" + name + "}"))
            return _mask(match)

        SINGLE_BRACE.sub(collect_single, remaining)

    return tuple(tokens)


def compare_placeholders(
    source: tuple[PlaceholderToken, ...], target: tuple[PlaceholderToken, ...]
) -> str | None:
    """Return a diagnostic message when placeholder sets differ, else None."""

    source_by_key = {token.key: token.label for token in source}
    target_by_key = {token.key: token.label for token in target}
    missing = sorted(source_by_key[key] for key in source_by_key.keys() - target_by_key.keys())
    unexpected = sorted(target_by_key[key] for key in target_by_key.keys() - source_by_key.keys())
    if not missing and not unexpected:
        return None
    pieces: list[str] = []
    if missing:
        pieces.append("missing " + ", ".join(missing))
    if unexpected:
        pieces.append("unexpected " + ", ".join(unexpected))
    return "Placeholder mismatch: " + "; ".join(pieces) + "."
