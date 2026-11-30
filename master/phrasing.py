"""How a sentence is said, before what it names: an order, a refusal, a question, a quotation or a description.

"github'a at" orders something. "github'a atma", "github'a atsam mı", "dün github'a at demiştim" and "'github'a at'
yazan bir düğme ekle" name the same words and order nothing.
"""

from __future__ import annotations

import re

_ASCII = {"calistir": "çalıştır", "calistirir": "çalıştırır", "goster": "göster", "gonder": "gönder", "ac": "aç", "durdurun": "durdurun", "uygulamayi": "uygulamayı", "veritabani": "veritabanı",
          "loglari": "logları", "dagit": "dağıt", "yukle": "yükle", "baslat": "başlat", "guncelle": "güncelle", "degistir": "değiştir"}
_VERBS = (r"(?:gönder|at|yolla|push\w*?|pushla|çalıştır|başlat|durdur|kapat|ekle|aç|dağıt|yükle|kur|sil|yap|paylaş|koy|dokun|değiştir|commit\s*(?:at|le|et)|et)")
_REFUSES_RE = re.compile(
    rf"\b{_VERBS}m[ae](?:y[ıi]n|s[ıi]n|k\s+istemiyorum)?(?![^\W\d_])|\bcommitleme\b|\bsakın\b|\bgerek\s+(?:yok|kalmadı)\b|\bistemiyorum\b|\bvazgeçtim\b|\bşimdilik\s+(?:kalsın|olmasın)\b"
    r"|\bönce\s+(?:bana\s+)?sor\b|\b(?:don't|do not|never)\b"
)
_REPORTED_RE = re.compile(r"[\"\u201c'\u2018][^\"\u201d'\u2019\n]{3,80}[\"\u201d'\u2019]\s*(?:yazan|diye|dedi|demek|yazısı)|\b(?:dedi|demiş\w*|demiştim|dedim|deseydim|dersem|desem|derken|yazarsam|yazsam|ne demek)\b")
_POLITE_RE = re.compile(r"\b\w+(?:[ae]r|[ıiuü]r|[ae]bilir)\s+m[ıiuü]s[ıiuü]n(?:[ıiuü]z)?\b")  # "atar mısın", "verebilir misin" ask for it
_QUESTION_RE = re.compile(
    r"\?\s*$|\bm[ıiuü](?:y[ıi]m|y[ıi]z|s[ıiuü]n)?\s*\??\s*$|\bm[ıiuü]\b(?=.*\?)|\bne\s+olur\b|\bnasıl\b(?!\s+görünüyor\s+aç)|\bneden\b|\bniye\b|\bne\s+zaman\b|\b\w+[sş](?:am|em|ak|ek)\b|\b\w+(?:ır|ir|ur|ür)sam\b|\b\w+(?:ır|ir|ur|ür)san\b|\bsence\b|\b(?:güvenli|mantıklı)\s+m[ıiuü]\b|\b(?:güvenli|mantıklı)\s+m[ıiuü]\b"
)
_UI_NOUN_RE = re.compile(r"\b(?:buton|düğme|sayfa|ekran|kart|menü|sekme|bölüm|ikon|başlık|rozet|panel|form|alan|anahtar|yazısı|linki|grafik|tablo)\w*|\b(?:kullanıcı|müşteri|ziyaretçi|üye)\w*|\b(?:sitede|sitemde|uygulamada|sitesinde)\b")
_EDIT_RE = re.compile(r"\b(?:ekle\w*|koy\w*|olsun|bulunsun|olacak|güzelleştir\w*|değiştir\w*|kaldır\w*|tasarla\w*|yap\b|büyüt\w*|küçült\w*)\b|\b\w+(?:ebil|abil)s[ıi]n(?:ler|lar)?\b")


def folded(text: str) -> str:
    """Lower case the Turkish way, with the usual words typed without Turkish letters restored."""
    turkish = re.search(r"[çğıöşüÇĞÖŞÜİ]", text)  # all-ASCII text keeps "I" as "i": "PROJEYI" means "projeyi"
    low = text.replace("I", "ı").replace("İ", "i").lower() if turkish else text.lower()
    low = re.sub(r"[cç]al[iı][sş]t[iı]r", "çalıştır", low)  # half-typed Turkish letters
    return re.sub(r"\b[a-z]+\b", lambda m: _ASCII.get(m[0], m[0]), low)


def refuses(low: str) -> bool:
    """The message says not to do it."""
    return bool(_REFUSES_RE.search(low))


def reports(low: str) -> bool:
    """The words are somebody's, quoted or remembered."""
    return bool(_REPORTED_RE.search(low))


def polite(low: str) -> bool:
    """"atar mısın": an order put as a question."""
    return bool(_POLITE_RE.search(low))


def asks(low: str) -> bool:
    """A question about it, not a polite way of ordering it."""
    return not _POLITE_RE.search(low) and bool(_QUESTION_RE.search(low))


def describes_a_screen(low: str) -> bool:
    """It is about what the app should show or let its users do."""
    return bool(_UI_NOUN_RE.search(low) and _EDIT_RE.search(low))
