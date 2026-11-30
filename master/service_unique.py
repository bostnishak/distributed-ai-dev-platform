""""Aynı saate iki randevu verilemesin": a rule about two records, enforced by fixed code and proven by sending both.

A rule written by the model is proven with one refused example, which cannot show that a second booking is refused.
So this kind of rule is read from the words here, and the service's own test sends the same booking twice.
"""

from __future__ import annotations

import re
from typing import Any

_NOT_AGAIN = r"(?:olmasın|olamaz|olamasın|verilemesin|verilmesin|verilemez|alınamasın|alınmasın|alınamaz|eklenemesin|eklenmesin|eklenemez|girilemesin|girilmesin|yapılamasın|yapılmasın|yapılamaz|açılamasın|kaydedilemesin|kaydedilmesin)"
SAYS_RE = re.compile(
    rf"[^.;\n]*\b(?:aynı\b[^.;\n]{{0,60}}?(?:iki|ikinci|birden fazla|tekrar)\b[^.;\n]{{0,50}}?{_NOT_AGAIN}|çakış\w*\s*{_NOT_AGAIN}|[\w-]+\s+(?:benzersiz\s+olsun|benzersiz\s+olmalı|tekrar\s+edemez|tekrar\s+etmesin))[^.;\n]*",
    re.IGNORECASE,
)
_WHEN_RE = re.compile(r"(?:^|_)(?:date|time|datetime|tarih|tarihi|saat|saati|slot)(?:_|$)|(?:start|end)_?(?:date|time)")
# what the sentence calls a thing -> what a field holding it is usually called
_WORDS = (("doktor", ("doctor", "doktor")), ("hasta", ("patient", "hasta")), ("oda", ("room", "oda")), ("masa", ("table", "masa")), ("koltuk", ("seat", "koltuk")),
          ("e-?posta|email|mail", ("email", "eposta", "mail")), ("isbn", ("isbn",)), ("plaka", ("plate", "plaka")), ("numara", ("number", "numara", "_no")), (r"\bkod", ("code", "kod")),
          ("kullanıcı adı", ("username",)), ("telefon", ("phone", "telefon")), (r"\bad[ıi]?\b|isim", ("name", "title", "ad", "isim")))


def _named(sentence: str, fields: list[str]) -> list[str]:
    found = []
    for word, marks in _WORDS:
        if re.search(word, sentence):
            found += [f for f in fields if any(f.lower() == m or (len(m) > 2 and m in f.lower()) for m in marks)]
    return found


def detect(prompt: str, resources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[{"resource", "fields"}] for the uniqueness rule the request states; empty when the fields are not certain."""
    said = SAYS_RE.search(prompt)
    if not said:
        return []
    sentence = said[0].replace("I", "ı").replace("İ", "i").lower()
    timed = bool(re.search(r"saat|gün|tarih|zaman|çakış|randevu|rezervasyon|seans", sentence))
    best: dict[str, Any] | None = None
    for resource in resources:
        fields = list(resource["fields"])
        when = [f for f in fields if _WHEN_RE.search(f.lower())] if timed else []
        who = _named(sentence, fields)
        chosen = list(dict.fromkeys(when + who))
        if (when if timed else who) and (best is None or len(chosen) > len(best["fields"])):
            best = {"resource": resource["name"], "fields": chosen}
    return [best] if best else []


def rest(prompt: str) -> str:
    """The request without the sentences this module enforces."""
    return SAYS_RE.sub(" ", prompt)


def told(rules: list[dict[str, Any]]) -> str:
    return "İş kuralları eklendi ve sınandı: " + "; ".join(f"`{r['resource']}` içinde aynı {' + '.join(r['fields'])} ile ikinci kayıt reddediliyor (409)" for r in rules) + "."
