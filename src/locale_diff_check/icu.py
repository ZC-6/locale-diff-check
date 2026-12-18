"""A small ICU MessageFormat parser used for validation and argument parity.

The parser covers the parts that localization catalogs use in practice:
simple arguments, ``plural``/``select``/``selectordinal`` with nested messages,
``offset:`` and ``#`` (treated as text), quoted braces, and opaque styles for
``number``/``date``/``time`` and other typed arguments.

It is intentionally not a full ICU implementation: plural categories are not
restricted to CLDR keywords, number/date skeletons are not type-checked, and
the exact style of a typed argument is not compared. Those limits are
documented in docs/rules.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from locale_diff_check.placeholders import extract_placeholders

ATTEMPT = re.compile(r"(?<!\{)\{\s*[A-Za-z_][A-Za-z0-9_]*\s*,\s*[A-Za-z_][A-Za-z0-9_-]*")
_BRANCH_KINDS = frozenset({"plural", "select", "selectordinal"})
_TOKEN_DELIMITERS = frozenset(" \t\r\n,{}")
_WS = frozenset(" \t\r\n")
_OFFSET_NUMBER = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")


@dataclass(frozen=True, slots=True)
class IcuArgument:
    """An argument reference: ``name`` plus its ICU type (``simple`` for none)."""

    name: str
    kind: str

    @property
    def label(self) -> str:
        if self.kind == "simple":
            return self.name
        return f"{self.name} ({self.kind})"


@dataclass(frozen=True, slots=True)
class IcuProblem:
    """A syntax problem with the character offset where it was detected."""

    message: str
    position: int


@dataclass(frozen=True, slots=True)
class IcuAnalysis:
    """Result of inspecting one string as a possible ICU message."""

    arguments: tuple[IcuArgument, ...] = ()
    errors: tuple[IcuProblem, ...] = ()
    attempted: bool = False


class _ParseError(Exception):
    def __init__(self, position: int, message: str) -> None:
        super().__init__(message)
        self.position = position
        self.message = message


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.n = len(text)
        self.pos = 0
        self.arguments: list[IcuArgument] = []

    def parse(self) -> tuple[IcuArgument, ...]:
        self._message(stop_at_brace=False)
        return tuple(self.arguments)

    def _message(self, *, stop_at_brace: bool) -> None:
        while self.pos < self.n:
            char = self.text[self.pos]
            if char == "'":
                self._quoted()
            elif char == "{":
                self._argument()
            elif char == "}":
                if stop_at_brace:
                    return
                raise _ParseError(self.pos, "Unmatched '}' in message.")
            else:
                self.pos += 1
        if stop_at_brace:
            raise _ParseError(self.pos, "Unterminated message: expected '}' before end of string.")

    def _quoted(self) -> None:
        # Apostrophe rules: '' is a literal apostrophe; '{', '}' and '#' start a
        # quoted literal terminated by the next single apostrophe.
        if self.pos + 1 < self.n and self.text[self.pos + 1] == "'":
            self.pos += 2
            return
        if self.pos + 1 < self.n and self.text[self.pos + 1] in "{}#":
            end = self.text.find("'", self.pos + 1)
            if end == -1:
                raise _ParseError(self.pos, "Unterminated quoted literal in message.")
            self.pos = end + 1
            return
        self.pos += 1

    def _skip_ws(self) -> None:
        while self.pos < self.n and self.text[self.pos] in _WS:
            self.pos += 1

    def _token(self) -> str:
        start = self.pos
        while self.pos < self.n and self.text[self.pos] not in _TOKEN_DELIMITERS:
            self.pos += 1
        return self.text[start : self.pos]

    def _argument(self) -> None:
        start = self.pos
        self.pos += 1  # {
        self._skip_ws()
        name = self._token()
        if not name:
            raise _ParseError(start, "Expected an argument name after '{'.")
        self._skip_ws()
        if self.pos >= self.n:
            raise _ParseError(start, f"Unterminated argument '{name}': expected '}}'.")
        char = self.text[self.pos]
        if char == "}":
            self.pos += 1
            self.arguments.append(IcuArgument(name, "simple"))
            return
        if char != ",":
            raise _ParseError(self.pos, f"Expected ',' or '}}' after argument name '{name}'.")
        self.pos += 1
        self._skip_ws()
        kind = self._token()
        if not kind:
            raise _ParseError(start, f"Expected an argument type for '{name}'.")
        self._skip_ws()
        if kind in _BRANCH_KINDS:
            if self.pos >= self.n or self.text[self.pos] != ",":
                raise _ParseError(self.pos, f"Expected ',' after type '{kind}' for '{name}'.")
            self.pos += 1
            self._choices(start, name, kind)
        else:
            self._opaque(start, name, kind)

    def _opaque(self, start: int, name: str, kind: str) -> None:
        if self.pos >= self.n:
            raise _ParseError(start, f"Unterminated argument '{name}': expected '}}'.")
        char = self.text[self.pos]
        if char == ",":
            self.pos += 1
            self._skip_ws()
            # Opaque style (number/date/time skeletons and other ICU types).
            if self.pos < self.n and self.text[self.pos] == "}":
                raise _ParseError(self.pos, f"Expected a style after ',' for '{name}'.")
            while self.pos < self.n and self.text[self.pos] != "}":
                if self.text[self.pos] in "{}":
                    raise _ParseError(
                        self.pos, f"Unexpected '{self.text[self.pos]}' in style for '{name}'."
                    )
                self.pos += 1
            if self.pos >= self.n:
                raise _ParseError(start, f"Unterminated argument '{name}': expected '}}'.")
            self.pos += 1
        elif char != "}":
            raise _ParseError(self.pos, f"Expected ',' or '}}' after type '{kind}' for '{name}'.")
        else:
            self.pos += 1
        self.arguments.append(IcuArgument(name, kind))

    def _choices(self, start: int, name: str, kind: str) -> None:
        selectors: set[str] = set()
        offset_seen = False
        while True:
            self._skip_ws()
            if self.pos >= self.n:
                raise _ParseError(start, f"Unterminated {kind} argument '{name}': expected '}}'.")
            if self.text[self.pos] == "}":
                self.pos += 1
                break
            token_pos = self.pos
            token = self._token()
            if not token:
                raise _ParseError(self.pos, f"Expected a selector in {kind} argument '{name}'.")
            if token.startswith("offset:"):
                offset_text = token[len("offset:") :]
                if kind == "select":
                    raise _ParseError(token_pos, "The 'offset:' option is not valid for select.")
                if offset_seen or selectors:
                    raise _ParseError(token_pos, "The 'offset:' option must come first.")
                if not _OFFSET_NUMBER.match(offset_text):
                    raise _ParseError(token_pos, f"Invalid plural offset '{offset_text}'.")
                offset_seen = True
                continue
            if token in selectors:
                raise _ParseError(
                    token_pos, f"Duplicate selector '{token}' in {kind} argument '{name}'."
                )
            selectors.add(token)
            self._skip_ws()
            if self.pos >= self.n or self.text[self.pos] != "{":
                raise _ParseError(
                    self.pos,
                    f"Expected '{{' after selector '{token}' in {kind} argument '{name}'.",
                )
            self.pos += 1
            self._message(stop_at_brace=True)
            self.pos += 1  # closing } of the branch
        if not selectors:
            raise _ParseError(start, f"{kind} argument '{name}' has no selectors.")
        if "other" not in selectors:
            raise _ParseError(
                start, f"{kind} argument '{name}' is missing the required 'other' selector."
            )
        self.arguments.append(IcuArgument(name, kind))


def analyze_icu(text: str) -> IcuAnalysis:
    """Inspect *text* if it appears to contain a typed ICU argument."""

    if not ATTEMPT.search(text):
        # No typed ICU argument: the string is handled by the placeholder
        # checker. Still expose plain {name} arguments so that argument parity
        # stays accurate when only one side of a translation pair uses ICU
        # syntax (for example, the translation accidentally dropped a plural).
        simple = tuple(
            IcuArgument(token.key.removeprefix("single:"), "simple")
            for token in extract_placeholders(text)
            if token.style == "single"
        )
        return IcuAnalysis(arguments=simple)
    parser = _Parser(text)
    try:
        arguments = parser.parse()
    except _ParseError as exc:
        return IcuAnalysis(
            arguments=tuple(parser.arguments),
            errors=(IcuProblem(exc.message, exc.position),),
            attempted=True,
        )
    return IcuAnalysis(arguments=arguments, errors=(), attempted=True)


def format_problem(problem: IcuProblem, text: str) -> str:
    """Format a syntax problem with a line/column hint relative to *text*."""

    prefix = text[: problem.position]
    line = prefix.count("\n") + 1
    column = len(prefix.rsplit("\n", 1)[-1]) + 1
    return f"{problem.message} (line {line}, column {column})"


def compare_icu_arguments(source: IcuAnalysis, target: IcuAnalysis) -> str | None:
    """Compare argument names and their ICU types as unordered sets."""

    source_labels = {argument.label for argument in source.arguments}
    target_labels = {argument.label for argument in target.arguments}
    missing = sorted(source_labels - target_labels)
    unexpected = sorted(target_labels - source_labels)
    if not missing and not unexpected:
        return None
    pieces: list[str] = []
    if missing:
        pieces.append("missing " + ", ".join(missing))
    if unexpected:
        pieces.append("unexpected " + ", ".join(unexpected))
    return "ICU argument mismatch: " + "; ".join(pieces) + "."
