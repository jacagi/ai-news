"""Direct quotes must be literal.

Every quotation in an article (its title, dek and body) has to appear word for word in the
text of one of its sources: a page read during research or a Bluesky post. Case, accents,
punctuation and spacing don't count, and an ellipsis or [editor's words] may stand for
omitted text. Quoted bits shorter than MIN_WORDS words are names and terms, not statements,
and aren't checked.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from html.parser import HTMLParser

MIN_WORDS = 3
MAX_TEXT = 3_000_000  # characters of a page that are searched

_QUOTE = re.compile(r"«([^«»]+)»|“([^“”]+)”|\"([^\"\n]+)\"")
_GAP = re.compile(r"\[[^\]]*\]|\.\.\.|…|[()]")  # omitted text, the editor's words, asides
_WORD = re.compile(r"[^\W_]+")


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.casefold())
    return _WORD.findall("".join(c for c in text if not unicodedata.combining(c)))


def _searchable(text: str) -> str:
    return f" {' '.join(_words(text[:MAX_TEXT]))} "


def find(text: str) -> list[str]:
    """The quotations in `text` that must be checked, in order, without repeats."""
    found: list[str] = []
    for match in _QUOTE.finditer(text.replace("&lt;", "<")):
        quote = " ".join(next(g for g in match.groups() if g is not None).split())
        if len(_words(quote)) >= MIN_WORDS and quote not in found:
            found.append(quote)
    return found


class Checker:
    """Checks quotations against a set of source texts, keyed by URL."""

    def __init__(self, texts: Mapping[str, str]):
        self.texts = {url: _searchable(text) for url, text in texts.items() if text}

    def source_of(self, quote: str) -> str | None:
        """The URL of a source that contains `quote`, or None."""
        fragments = [" ".join(words) for part in _GAP.split(quote) if (words := _words(part))]
        for url, text in self.texts.items():
            if all(f" {fragment} " in text for fragment in fragments):
                return url
        return None

    def unverified(self, texts: Iterable[str]) -> list[str]:
        """Quotations in `texts` that no source contains."""
        return [q for t in texts for q in find(t) if self.source_of(q) is None]


def problems(quotes: list[str], unreadable: Iterable[str] = ()) -> list[str]:
    """Problem messages for unverified quotations, for desk sessions and the gate."""
    if not quotes:
        return []
    unreadable = list(unreadable)
    note = (f" (these sources can't be read as text, so can't back a quotation: {', '.join(unreadable)})"
            if unreadable else "")
    return [f"the quotation «{q}» is not word for word in any of the sources: quote the source exactly, "
            f"or report it without quotation marks{note}" for q in quotes]


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    """The visible text of a web page."""
    parser = _Text()
    parser.feed(html[:MAX_TEXT])
    parser.close()
    return " ".join(parser.parts)
