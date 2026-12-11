"""Checks of the model's specification against the document itself (PB-60, PB-61).

A rule in the prompt is not enough: after the model answers, every item of the document's data list must be an
entity (with the document's own spelling), and an open question about something the document already answers is
dropped. Both checks read only the document; nothing is invented beyond the item's name.
"""

from __future__ import annotations

import re
from typing import Any

_SECTION = re.compile(r"^#{1,4}\s*(?:\d+[.)]?\s*)?(?:veri(?:ler)?|veri modeli|data|data model)\b[^\n]*$", re.IGNORECASE | re.MULTILINE)
_LIST_START = re.compile(r"(?:saklar|tutar|içerir|stores|keeps|includes)\s*:", re.IGNORECASE)
_STOP = frozenset({
    "nasıl", "hangi", "olacak", "olmalı", "edilecek", "yapılacak", "sistem", "sistemi", "sistemde", "mıdır", "midir", "kadar",
    "gerekiyor", "gerekli", "belirtilmemiş", "belgede", "dokümanda", "acaba", "which", "should", "will", "what", "there",
    "olarak", "için", "veya", "ile", "bir", "her", "mı", "mi", "the", "and", "for", "how", "olur", "var", "yok", "kaç", "ne", "nedir",
})
_MIN_SHARED = 2
_ANSWERED_SHARE = 0.6
_STEM = 5


_ASCII = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def _fold(text: str) -> str:
    """Lower case without Turkish letters: models often write names in ASCII (Bolum for Bölüm)."""
    return text.replace("I", "ı").replace("İ", "i").lower().translate(_ASCII)


_STOP_FOLDED = frozenset(_fold(w) for w in _STOP)


def _stems(text: str) -> set[str]:
    return {w[:_STEM] for w in re.findall(r"[a-z0-9]+", _fold(text)) if len(w) >= 3 and w not in _STOP_FOLDED}


def _shared(wanted: set[str], have: set[str]) -> set[str]:
    """Key words of `wanted` found in `have`; a short word matches a longer one that starts with it (saat ~ saatten)."""
    return {w for w in wanted if any(h.startswith(w) or w.startswith(h) for h in have)}


def _upper_first(text: str) -> str:
    head = {"i": "İ", "ı": "I"}.get(text[:1], text[:1].upper())
    return head + text[1:]


def data_items(document: str) -> list[str]:
    """The items of the document's data list ("Sistem en az şu bilgileri saklar: a, b ve c."), as the document writes them."""
    found = _SECTION.search(document)
    if not found:
        return []
    rest = document[found.end():]
    body = rest[: m.start()] if (m := re.search(r"^#{1,4}\s", rest, re.MULTILINE)) else rest
    bullets = re.findall(r"^\s*[-*]\s+(?:\*\*)?([^:*\n]+)", body, re.MULTILINE)
    if bullets:
        return [b.strip(" .") for b in bullets if b.strip(" .")]
    start = _LIST_START.search(body)
    text = " ".join(body[start.end():].split()) if start else ""
    text = text.split(".")[0]
    parts = re.split(r",\s*|\s+ve\s+|\s+and\s+", text)
    return [p.strip(" .") for p in parts if p.strip(" .")]


def _same(item: str, name: str) -> bool:
    a, b = _stems(item), _stems(name)
    if not a or not b:
        return False
    return a <= b or b <= a or (len(a & b) >= 1 and len(a & b) >= min(len(a), len(b)))


def missing_entities(document: str, entity_names: list[str]) -> list[str]:
    """Data-list items that no entity of the specification covers, with the document's spelling, first letter upper-cased."""
    out = []
    for item in data_items(document):
        if not any(_same(item, name) for name in entity_names):
            out.append(_upper_first(item))
    return out


def _sentences(document: str) -> list[str]:
    """One requirement item (a bullet, with its wrapped lines) or one paragraph each: an answer is often two sentences."""
    return [s for s in re.split(r"\n\s*[-*]\s+|\n\s*\n|\n#{1,6}\s", document) if s.strip()]


def answered(question: str, document: str) -> bool:
    """A question is answered when one item of the document holds most of its key words and the document mentions all of them."""
    wanted = _stems(question)
    if len(wanted) < _MIN_SHARED:
        return False
    if _shared(wanted, _stems(document)) != wanted:
        return False  # the question brings up something the document never mentions (SMS, payment...): it stays open
    for sentence in _sentences(document):
        shared = _shared(wanted, _stems(sentence))
        if len(shared) >= _MIN_SHARED and len(shared) / len(wanted) >= _ANSWERED_SHARE:
            return True
    return False


def checked(spec: Any, document: str, entity_type: Any) -> list[str]:
    """Apply both checks to `spec` in place; returns notes on what changed."""
    notes = []
    added = missing_entities(document, [e.name for e in spec.entities])
    for name in added:
        spec.entities.append(entity_type(name=name, description=f"Belgenin veri listesinde geçiyor: {name}.", fields=[]))
    if added:
        notes.append("Belgenin veri listesinden eklenen varlıklar: " + ", ".join(added) + ".")
    kept = [q for q in spec.open_questions if not answered(q, document)]
    if len(kept) < len(spec.open_questions):
        notes.append(f"Belgede cevabı olan {len(spec.open_questions) - len(kept)} açık soru çıkarıldı.")
    spec.open_questions = kept
    return notes
