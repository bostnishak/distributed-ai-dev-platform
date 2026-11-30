"""Spelling mistakes that are certain, found by code, so a correction does not invent errors or miss the plain ones."""

from __future__ import annotations

import re

_ASKS_RE = re.compile(r"yazım|imla|\bdüzelt\w*[^:]{0,40}:|hatalarını\s+(?:bul|düzelt)", re.IGNORECASE)
_WORDS = {"herşey": "her şey", "birşey": "bir şey", "hiçbirşey": "hiçbir şey", "herzaman": "her zaman", "birsürü": "bir sürü", "bir çok": "birçok", "hiç bir": "hiçbir",
          "her hangi": "herhangi", "yanlız": "yalnız", "yalnış": "yanlış", "herkez": "herkes", "şöför": "şoför", "süpriz": "sürpriz", "eşortman": "eşofman",
          "orjinal": "orijinal", "makina": "makine", "insiyatif": "inisiyatif", "traş": "tıraş"}
# "gidiyormu", "geldinmi": the question particle is written apart
_PARTICLE_RE = re.compile(r"\b(\w{2,}(?:yor|acak|ecek|miş|mış|muş|müş|dı|di|du|dü|ar|er|ır|ir|ur|ür))(m[ıiuü])((?:y[ıiuü]m|y[dm]\w*|s[ıiuü]n\w*|y[ıiuü]z)?)\b")
_QUOTED_RE = re.compile(r"[\"'\u2018\u201c](.{6,600}?)[\"'\u2019\u201d]\s*$|:\s*(.{6,600})$", re.DOTALL)
_NOT_QUESTIONS = {"kardırmı", "hamurmu", "yağmurmu"}


def mistakes(text: str) -> list[tuple[str, str]]:
    """(as written, as it should be) for every certain mistake in the text."""
    low = text.replace("I", "ı").replace("İ", "i").lower()
    found = [(wrong, right) for wrong, right in _WORDS.items() if wrong.strip() != right.strip() and re.search(rf"\b{wrong.strip()}\b", low)]
    for match in _PARTICLE_RE.finditer(low):
        if match[0] not in _NOT_QUESTIONS:
            found.append((match[0], f"{match[1]} {match[2]}{match[3]}"))
    return list(dict.fromkeys(found))


def verified(prompt: str) -> str:
    """The facts to put before a request to correct spelling; "" for anything else."""
    if len(prompt) > 1500 or not _ASKS_RE.search(prompt):
        return ""
    quoted = _QUOTED_RE.search(prompt.strip())
    found = mistakes(next((g for g in quoted.groups() if g), "") if quoted else "")
    if not found:
        return ""
    listed = "; ".join(f"\"{wrong}\" -> \"{right}\"" for wrong, right in found)
    return (f"DOĞRULANMIŞ YAZIM HATALARI (kesin): {listed}. Bunların hepsini düzelt ve her birinin kuralını kısaca açıkla. "
            "Metinde gerçekten olmayan bir hata ekleme; \"bende/ben de\", \"de/da\" gibi anlam gerektiren durumları cümlenin anlamına göre ayrıca denetle.")
