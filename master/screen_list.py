"""The pages a request lists, however the list is written: commas, "ve", numbers, one per line, with notes in brackets."""

from __future__ import annotations

import re

_HEAD_RE = re.compile(r"(?:ekranlar|sayfalar|pages|screens|sayfal[ıi]\s+olsun)\s*:[ \t]*", re.IGNORECASE)
_BULLET_RE = re.compile(r"^\s*(?:[-*\u2022]|\d{1,2}[.)])\s*(.+)$")
_NUMBERED_RE = re.compile(r"(?:^|\s)\d{1,2}\)\s*")


def _sentence(text: str) -> str:
    """Up to the end of the sentence or line; a full stop inside brackets does not end it."""
    depth = 0
    for at, char in enumerate(text):
        depth += (char == "(") - (char == ")")
        if char == "\n" or (char == "." and depth <= 0 and (at + 1 == len(text) or text[at + 1].isspace())):
            return text[:at]
    return text


def _top_commas(text: str) -> list[str]:
    parts, depth, current = [], 0, ""
    for char in text:
        depth += (char == "(") - (char == ")")
        if char in ",;" and depth <= 0:
            parts.append(current)
            current = ""
        else:
            current += char
    return [p.strip() for p in (*parts, current) if p.strip()]


def _pieces(prompt: str, after: str) -> list[str]:
    first = after.split("\n", 1)[0].strip()
    if not first:  # one per line
        found = []
        for line in after.lstrip("\n").split("\n"):
            bullet = _BULLET_RE.match(line)
            if not bullet:
                break
            found.append(bullet.group(1).strip())
        return found
    if first.startswith("1)"):
        return [p.strip(" ,.;") for p in _NUMBERED_RE.split(first) if p.strip(" ,.;")]
    sentence = _sentence(after)
    parts = _top_commas(sentence)
    if len(parts) == 1 and len(sentence.split()) <= 2:  # a full stop typed where a comma was meant
        following = _top_commas(_sentence(after[len(sentence) + 1 :].lstrip()))
        if len(following) >= 2 and all(len(p.split()) <= 3 for p in following):
            parts += following
    if parts and "(" not in parts[-1] and f"{parts[-1]}:" not in prompt:  # "özet, üyeler ve ödemeler"
        parts[-1:] = [p.strip() for p in re.split(r"\s+(?:ve|and)\s+", parts[-1]) if p.strip()]
    return parts


def _named(piece: str) -> tuple[str, str]:
    """("Antrenörler", "liste ve form (ad, uzmanlık)") from one item of the list."""
    found = re.match(r"^([^(:\u2013\u2014]+?)\s*(?:(?:\s-\s|[:\u2013\u2014])\s*(.*)|(\(.*))?$", piece.strip(), re.DOTALL)
    name, note = (found.group(1), found.group(2) or found.group(3) or "") if found else (piece, "")
    name = name.strip(" .")[:40]
    return name[:1].replace("i", "İ").upper() + name[1:], note.strip()


def listed(prompt: str) -> list[tuple[str, str]]:
    """(name, note) of every page of an explicit list; empty when the request has no such list."""
    head = _HEAD_RE.search(prompt)
    if not head:
        return []
    found = [_named(p) for p in _pieces(prompt, prompt[head.end() :])]
    unique: dict[str, str] = {}
    for name, note in found:
        if name:
            unique.setdefault(name, note)
    return list(unique.items())
