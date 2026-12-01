"""A figure that does appear in a source may still be used for something else there; those are named.

Compared are the words around the figure in the document and in the source. Sharing fewer than two of them is reason
to look, not proof that it is wrong; sharing two is no proof that it is right.
"""

from __future__ import annotations

import re
from typing import Any

from prompt_loader import load_prompt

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


def _pairs(spec: dict[str, Any], sources: str) -> list[tuple[str, str, str]]:
    """(figure, the report's sentence, the source sentences with that figure), for figures both mention."""
    def sentences(texts: list[str]) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for part in (p.strip() for text in texts for p in _SENTENCE_RE.split(text)):
            for number in _NUMBER_RE.findall(part):
                if len(re.sub(r"\D", "", number)) >= 2:
                    found.setdefault(re.sub(r"\D", "", number), []).append(part[:240])
        return found

    told = sentences([sources])
    written = sentences(_texts({key: value for key, value in spec.items() if key != "sources"}))
    return [(number, places[0], " / ".join(told[number][:3])) for number, places in written.items() if number in told]


async def judged(spec: dict[str, Any], sources: str) -> list[str]:
    """The figures the local model reads as used for something else; the word comparison when it cannot be asked."""
    import multimodal_studio

    pairs = _pairs(spec, sources)[:20]
    if not pairs:
        return doubtful(spec, sources)
    listed = "\n".join(f"{i}. Rapor: {said} || Kaynak: {source}" for i, (_, said, source) in enumerate(pairs, 1))
    answer = await multimodal_studio._llm_json_call(load_prompt("judge_figures.txt"), listed, await multimodal_studio.pick_best_model("general"), 300)
    if not isinstance(answer, dict) or not isinstance(answer.get("yanlis"), list):
        return doubtful(spec, sources)
    return [pairs[int(i) - 1][0] for i in answer["yanlis"] if str(i).isdigit() and 0 < int(i) <= len(pairs)]
