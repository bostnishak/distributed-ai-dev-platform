"""API paths in a specification, made consistent: one spelling per resource, the Turkish plural of its entity.

A small analysis model writes /api/etkinlikler for listing and /api/etkinliklar for adding the same entity; the agents then
build two different routes and the pages call neither. A resource name close to the entity's plural is set to that plural.
"""

from __future__ import annotations

import re
from typing import Any

_ASCII = str.maketrans("çğıöşüâîûÇĞİÖŞÜ", "cgiosuaiuCGIOSU")
_BACK_VOWELS = set("aıou")
_ACTION = re.compile(r"^(/api/[^/{}]+(?:/\{[^/{}]+\})?)/(?:listele|ekle|olustur|guncelle|sil|getir|detay|kaydet|duzenle|list|add|create|update|delete)$", re.IGNORECASE)
_VERB_TAIL = re.compile(r'^(/api/)([^/{}]+)/[A-Za-z_]+$')
_CLOSE = 3  # letters that may differ before a name is taken for a misspelling


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.translate(_ASCII).lower()).strip("_")


def plural(entity: str) -> str:
    """kitap -> kitaplar, etkinlik -> etkinlikler, katılımcı -> katilimcilar (vowel harmony on the original letters)."""
    word = entity.strip().split()[-1] if entity.strip() else ""
    vowels = [c for c in word.lower() if c in "aeıioöuü"]
    suffix = "lar" if vowels and vowels[-1] in _BACK_VOWELS else "ler"
    folded = _fold(entity)
    return folded if folded.endswith(("lar", "ler")) else folded + suffix


def _distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def tidy(endpoints: list[Any], entities: list[Any]) -> list[Any]:
    """The endpoints with each resource segment spelled as its entity's plural when it is a near miss; duplicates dropped."""
    names = {_fold(getattr(e, "name", "")): getattr(e, "name", "") for e in entities}
    kept: dict[tuple[str, str], Any] = {}
    for endpoint in endpoints:
        bare = _ACTION.sub(lambda m: m[1], endpoint.path)  # /api/hastalar/ekle, /api/hastalar/{id}/sil -> the resource itself
        if bare != endpoint.path:
            endpoint = endpoint.model_copy(update={"path": bare})
        entity = names.get(_fold(getattr(endpoint, "entity", "")))
        if entity and (named := _VERB_TAIL.match(endpoint.path)) and _distance(_fold(named[2]), plural(entity)) <= _CLOSE:  # /api/hastalar/liste, /api/randevular/al
            endpoint = endpoint.model_copy(update={"path": named[1] + named[2]})
        found = re.match(r"^(/api/)([^/{}]+)(.*)$", endpoint.path)
        if entity and found:
            wanted = plural(entity)
            if found[2] != wanted and _distance(_fold(found[2]), wanted) <= _CLOSE:
                endpoint = endpoint.model_copy(update={"path": f"{found[1]}{wanted}{found[3]}"})
        kept.setdefault((endpoint.method, endpoint.path.rstrip("/").lower()), endpoint)
    for (method, path), endpoint in list(kept.items()):  # a collection records can be added to also changes, reads and deletes a record by id
        if method == "POST" and re.fullmatch(r"/api/[^/{}]+", path):
            for add, text in (("GET", "Tek kaydı getirir."), ("PUT", "Kaydı günceller."), ("DELETE", "Kaydı siler.")):
                kept.setdefault((add, f"{path}/{{id}}"), endpoint.model_copy(update={"method": add, "path": f"{path}/{{id}}", "description": text}))
        elif method in ("PUT", "PATCH", "DELETE") and re.fullmatch(r"/api/[^/{}]+/\{[^/{}]+\}", path) and ("GET", path) not in kept:
            kept[("GET", path)] = endpoint.model_copy(update={"method": "GET", "description": "Tek kaydı getirir."})
    return list(kept.values())
