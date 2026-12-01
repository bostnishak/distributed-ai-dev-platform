"""A figure that does appear in a source may still be used for something else there; those are named.

Compared are the words around the figure in the document and in the source. Sharing fewer than two of them is reason
to look, not proof that it is wrong; sharing two is no proof that it is right.
"""

from __future__ import annotations

import re
from typing import Any

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_WORD_RE = re.compile(r"[^\W\d_]{4,}")
_COMMON = {"olar", "olan", "daha", "için", "göre", "yılı", "yıld", "ise", "olmu", "ulaş", "yükse", "arttı", "artış", "toplam", "oran", "yüzde", "that", "with", "from", "this", "were"}


def _stems(sentence: str) -> set[str]:
    return {word.casefold()[:5] for word in _WORD_RE.findall(sentence)} - _COMMON


def _texts(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [text for item in items for text in _texts(item)]


def _around(texts: list[str]) -> dict[str, list[set[str]]]:
    """For every figure of two digits or more, the word stems of each sentence it stands in."""
    found: dict[str, list[set[str]]] = {}
    for sentence in (part for text in texts for part in _SENTENCE_RE.split(text)):
        for number in _NUMBER_RE.findall(sentence):
            digits = re.sub(r"\D", "", number)
            if len(digits) >= 2 and not (len(digits) == 4 and digits.startswith(("19", "20"))):
                found.setdefault(digits, []).append(_stems(sentence))
    return found


def doubtful(spec: dict[str, Any], sources: str) -> list[str]:
    """The figures the sources mention only in sentences about something else."""
    told = _around([sources])
    written = _around(_texts({key: value for key, value in spec.items() if key != "sources"}))
    return [number for number, places in written.items() if number in told and all(len(place & source) < 2 for place in places for source in told[number])]
