"""HTML tag/attribute parity for translations that contain inline markup."""

from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser


class _TagCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.tokens: list[str] = []

    @staticmethod
    def _start_token(tag: str, attrs: list[tuple[str, str | None]]) -> str:
        names = sorted(name for name, _value in attrs)
        inner = " ".join([tag, *names]) if names else tag
        return f"<{inner}>"

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tokens.append(self._start_token(tag, attrs))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # <br/> and <br> are equivalent for translation-parity purposes.
        self.tokens.append(self._start_token(tag, attrs))

    def handle_endtag(self, tag: str) -> None:
        self.tokens.append(f"</{tag}>")


def extract_markup_tokens(text: str) -> tuple[str, ...]:
    """Return a canonical, ordered list of tag tokens found in *text*.

    Start tags carry their sorted attribute *names* only, e.g. ``<a href target>``.
    Attribute values, text content, entities and whitespace inside tags are
    ignored. ``<br>`` and ``<br/>`` produce the same token.
    """

    collector = _TagCollector()
    collector.feed(text)
    collector.close()
    return tuple(collector.tokens)


def _differences(source: Counter[str], target: Counter[str]) -> dict[str, int]:
    return dict((source - target).items())


def _describe(counter: dict[str, int]) -> str:
    pieces = []
    for token, count in sorted(counter.items()):
        pieces.append(f"{count}x {token}" if count > 1 else token)
    return ", ".join(pieces)


def compare_markup(source_text: str, target_text: str) -> str | None:
    """Return a diagnostic message when HTML tokens differ, else None."""

    source = Counter(extract_markup_tokens(source_text))
    target = Counter(extract_markup_tokens(target_text))
    missing = _differences(source, target)
    unexpected = _differences(target, source)
    if not missing and not unexpected:
        return None
    pieces: list[str] = []
    if missing:
        pieces.append("missing " + _describe(missing))
    if unexpected:
        pieces.append("unexpected " + _describe(unexpected))
    return "HTML markup differs from source: " + "; ".join(pieces) + "."
