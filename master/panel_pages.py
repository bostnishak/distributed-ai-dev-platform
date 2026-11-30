"""The name of a page a message asks to add, in the ways people say it."""

from __future__ import annotations

import re

_KIND = r"(?:sayfa(?:sı|lar)?|sekme(?:si)?|ekran(?:ı)?|bölüm(?:ü)?)"
_WISH = r"(?:ekle\w*|olsun|koy\w*|yap\w*|lazım|aç(?:ın|ar\s+mısın)?\b)"
_NEW_PAGE_RE = re.compile(rf"((?:[^\W\d_]{{2,}}\s+){{1,5}}){_KIND}\s+(?:da\s+|de\s+)?{_WISH}")
# the name comes after the colon
_AFTER_RE = re.compile(rf"(?:\b(?:yeni|bir)\s+{_KIND}(?:\s+daha)?(?:\s+ekle\w*)?|\b{_KIND}(?:\s+daha)?\s+ekle\w*)\s*:\s*([^\W\d_][^.:,\n]{{1,40}})")
# the name comes before the word that says it is a name
_CALLED_RE = re.compile(rf"([^\W\d_]{{2,}}(?:\s+[^\W\d_]{{2,}})?)\s+(?:diye|adında|isimli|adlı)\s+(?:bir\s+)?(?:yeni\s+)?{_KIND}(?:\s+daha)?\s*(?:{_WISH}|$)")
_INSIDE_RE = re.compile(r"\b(?:sayfa|ekran|sekme)(?:s[ıi]n[ae]|y[ae]\b|ya\b|s[ıi]nda|da\b|n[ıi]n)|\bbu\s+(?:sayfa|ekran)")  # a part of a page that exists
_DOES_RE = re.compile(r"(?:yen|yan|eren|iren|sunan|tutan)$")  # "listeleyen", "gösteren": what the page does, not its name
_NOT_A_NAME = {"bir", "yeni", "ayrı", "şu", "bu", "de", "da", "ayrıca", "ek", "mevcut", "lütfen", "bana", "daha", "için"}
_NOT_PART = {"olan", "bulunan", "içeren", "icin", "için", "formu", "formlu"}  # how the page is described, not what it is called


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def _title(words: list[str]) -> str:
    return " ".join(w[:1].replace("i", "İ").replace("ı", "I").upper() + w[1:] for w in words)


def _described(words: list[str]) -> list[str]:
    does = bool(words) and bool(_DOES_RE.search(words[-1]))
    while words and (_DOES_RE.search(words[-1]) or words[-1] in _NOT_PART):
        words.pop()
    if does and words and words[-1].endswith(("leri", "ları")):  # "üyeleri listeleyen": the object's suffix is not part of the name
        words[-1] = words[-1][:-1]
    elif does and words and words[-1].endswith(("ini", "ını", "unu", "ünü")):  # "ders saatlerini gösteren" -> "Ders Saatleri"
        words[-1] = words[-1][:-2]
    return words[-2:]


def new_page_name(prompt: str, existing: list[str]) -> str:
    low = _low(prompt).strip()
    if found := _AFTER_RE.search(low) or _CALLED_RE.search(low):
        words = [w for w in found.group(1).split() if w not in _NOT_A_NAME][-3:]
    elif found := _NEW_PAGE_RE.search(low):
        if "bölüm" in found[0] and _INSIDE_RE.search(low):
            return ""
        words = _described([w for w in found.group(1).split() if w not in _NOT_A_NAME])
    else:
        return ""
    name = _title(words)
    return "" if not name or any(_same_page(_low(name), _low(e), low) for e in existing) else name


def _same_page(name: str, existing: str, message: str) -> bool:
    """"Gecikmeyen Üyeler" is a new page beside "Üyeler" when it is to be added; "Sepet olsun" is the page there is."""
    if name in existing:
        return True
    return existing in name and not re.search(r"\bekle\w*", message)
