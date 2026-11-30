"""What must never fall out of a long conversation: the user's own constraints.

When old turns are compacted, sentences that fix a colour, a size, a quoted label, a rule or a name are lifted out
verbatim from every earlier user message, however long ago it was said.
"""

from __future__ import annotations

import re

_PIN_RE = re.compile(
    r"#[0-9a-fA-F]{6}\b|\b\d+\s*px\b|[\"“][^\"“”\n]{2,40}[\"”]|\b(?:asla|hiçbir|her zaman|bundan sonra|mutlaka|zorunlu|olmalı|olmasın|kullanma|never|always|must)\b"
    r"|\b(?:adı|ismi|kodu|numarası)\b",
    re.IGNORECASE,
)
_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def from_older_turns(items: list, window: int) -> str:
    """A note with the rules the user set in turns that no longer fit the history window ('' when there are none)."""
    older = [{"role": i.get("role"), "content": str(i.get("text", ""))} for i in items[:-window] if isinstance(i, dict)]
    rules = pinned(older)
    return f"KULLANICININ BU SOHBETİN BAŞINDA SÖYLEDİKLERİ (aynen geçerli, sorulursa bunlardan yanıtla):\n{rules}" if rules else ""


def journal(items: list, window: int, budget: int = 8000) -> str:
    """Every earlier request of this conversation, in order and shortened to fit ('' while all turns are still in the window)."""
    older = [" ".join(str(i.get("text", "")).split()) for i in items[:-window] if isinstance(i, dict) and i.get("role") == "user"]
    asked = [text for text in older if text]
    if not asked:
        return ""
    width = max(40, min(200, budget // len(asked) - 8))
    lines = [f"{number}. {text[:width]}" for number, text in enumerate(asked, 1)]
    if sum(map(len, lines)) > budget:  # far too many for one page: the beginning and the latest ones
        lines = [*lines[:10], "...", *lines[-(budget // (width + 8) - 11) :]]
    return "BU SOHBETTE DAHA ÖNCE SIRAYLA İSTENENLER (hepsi bu sohbetin parçası; sorulursa bunlardan yanıtla):\n" + "\n".join(lines)


def pinned(messages: list[dict[str, str]], budget: int = 3000) -> str:
    """Constraint sentences of the user's messages, newest wording first when the budget is short."""
    found: list[str] = []
    seen: set[str] = set()
    used = 0
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        for sentence in _SPLIT_RE.split(message.get("content", "")):
            sentence = sentence.strip()
            key = sentence.casefold()
            if not 6 <= len(sentence) <= 300 or key in seen or not _PIN_RE.search(sentence):
                continue
            if used + len(sentence) > budget:
                continue
            seen.add(key)
            found.append(sentence)
            used += len(sentence)
    return "\n".join(f"- {s}" for s in reversed(found))
