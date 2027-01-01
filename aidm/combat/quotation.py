"""AIDM-DES-001.4.2 — find the words a model means when it quotes a rule text.

Purpose: A reading must rest on words that really stand in the approved text. The model shows which words; it does not
         always copy them letter for letter. Python finds the place and keeps the text's own words, never the model's.
Usage:   real = locate("The sleeper sees nothing.", (text,))      # the text's own words, or None
Change Log: 2026-12-30 COSTA — first version: a reading was refused because of a capital letter or one small word.
            2027-01-01 COSTA — sentence(): a quoted passage in full, for somebody who reads it without the rest.

Forgiven: capital letters, marks, articles, words of the text left out, and in a longer quotation one or two small slips.
What is never forgiven: a number, or a word that turns a rule round (not, no, only, unless ...), that the quotation has
and the text has not, or the other way about. Then the quotation is not found and the model is asked again.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

_TOKEN = re.compile(r"\w+(?:[+'’./-]\w+)*")
_TURNS = frozenset("not no never none nothing nobody neither nor cannot can't only unless except without but".split())
_ARTICLES = frozenset(("a", "an", "the"))
_MAX_SLIPS = 2                      # other words the quotation may have and the text not; never its first or its last


def _tokens(text: str) -> list[tuple[str, int, int]]:
    found = ((m.group().casefold().replace("’", "'"), m.start(), m.end()) for m in _TOKEN.finditer(text))
    return [t for t in found if t[0] not in _ARTICLES]


def _weighty(words: Iterable[str]) -> frozenset[str]:
    return frozenset(w for w in words if w in _TURNS or any(c.isdigit() for c in w))


def _ends(text: str) -> int:
    """How many sentences end inside this stretch, so that words of two rules are never joined into one."""
    return len(re.findall(r"[.!?;](?=\s)", text.strip()))


def sentence(passage: str, text: str) -> str:
    """The whole sentence (or sentences) of the text in which this passage stands. The passage itself when it is not there."""
    at = text.find(passage)
    if at < 0:
        return passage
    begins = max((m.end() for m in re.finditer(r"[.!?]\s+", text) if m.end() <= at), default=0)
    ends = next((m.end() for m in re.finditer(r"[.!?](?=\s|$)", text) if m.end() >= at + len(passage)), len(text))
    return text[begins:ends].strip()


def _alignments(wanted: list[str], words: list[str], slips: int):
    """(matched, first, last) for every stretch of words that holds nearly all the wanted ones, in their order."""
    size, reach = len(wanted), 2 * len(wanted) + 4
    for first in range(len(words)):
        if words[first] != wanted[0]:
            continue
        row = [0] * (size + 1)
        for last in range(first, min(len(words), first + reach)):
            corner = 0
            for n, w in enumerate(wanted, 1):
                corner, row[n] = row[n], (corner + 1 if w == words[last] else max(row[n], row[n - 1]))
            if row[size] >= size - slips and words[last] == wanted[-1]:
                yield row[size], first, last


def locate(passage: str, texts: Iterable[str]) -> str | None:
    """The words of one text that this passage quotes, or None when no text says them."""
    texts = tuple(texts)
    if len(passage.strip()) >= 3 and any(passage in t for t in texts):
        return passage
    wanted = [w for w, _, _ in _tokens(passage)]
    if len(wanted) < 3:
        return None
    slips, weighty, ends = min(_MAX_SLIPS, len(wanted) // 6), _weighty(wanted), _ends(passage)
    best = None
    for text in texts:
        tokens = _tokens(text)
        for matched, first, last in _alignments(wanted, [w for w, _, _ in tokens], slips):
            words, start, end = tokens[first:last + 1], tokens[first][1], tokens[last][2]
            if _weighty(w for w, _, _ in words) != weighty or _ends(text[start:end]) > ends:
                continue
            rank = (matched, first - last)
            if best is None or rank > best[0]:
                full = passage.rstrip()[-1:] in tuple(".!?") and text[end:end + 1] in tuple(".!?")
                article = re.search(r"\b(?:an?|the)\s+$", text[:start], re.IGNORECASE)
                best = rank, text[article.start() if article else start:end + full]
    return best and best[1]
