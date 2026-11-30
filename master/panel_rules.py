"""The filter a screen's words ask for, read by fixed code; anything not certain is left alone.

"gecikmemiş" is the opposite of "geciken" and a chart or a late-fee calculation is not a filtered list at all.
"""

from __future__ import annotations

import re
from typing import Any

_SOON_DAYS = 30
_N = r"(\d+(?:[.,]\d+)?)"
_UNIT = r"(?:\s*(?:tl|lira\w*|₺|adet|kg))?"
_PAST_RE = re.compile(r"gecik\w*|\b(?:süresi|tarihi|vadesi|günü)\s+(?:geç(?:miş|en|me)\w*|dol(?:muş|an|ma)\w*|bit(?:en|miş|me)\w*)")
_NOT_PAST_RE = re.compile(r"gecik(?:memiş|meyen)\w*|\b(?:süresi|tarihi|vadesi|günü)\s+(?:geçme|dolma|bitme)(?:miş|yen|mış|yan)\w*")
_SOON_RE = re.compile(r"yaklaşan\w*|\b(?:süresi|tarihi|vadesi|üyeliği)\s+(?:dolacak|bitecek|dolmak üzere|bitmek üzere)\w*|yakında\s+(?:bitecek|dolacak)\w*")
_LESS_RE = re.compile(rf"{_N}{_UNIT}\s*['\u2019]?\s*(?:d[ae]n|t[ae]n)?\s+(?:daha\s+)?(?:az|düşük|küçük|ucuz)\w*|{_N}{_UNIT}\s*['\u2019]?\s*(?:[ıiuü]n)?\s+alt(?:ı\b|ında|ındaki|ına)")
_MORE_RE = re.compile(rf"{_N}{_UNIT}\s*['\u2019]?\s*(?:d[ae]n|t[ae]n)\s+(?:daha\s+)?(?:fazla|çok|yüksek|büyük|pahalı)\w*|{_N}{_UNIT}\s*['\u2019]?\s*(?:[ıiuü]n)?\s+(?:üzer(?:i\b|inde|indeki|ine)|üst(?:ü\b|ünde|ündeki|üne))")
_BETWEEN_RE = re.compile(rf"{_N}{_UNIT}\s*(?:ile|-|\u2013)\s*{_N}{_UNIT}\s+aras")
_TOP_RE = re.compile(r"\ben\s+(pahalı|ucuz|yüksek|düşük|çok|az)\s+(?:(?:fiyatlı|stoklu|borcu\s+olan)\s+)?(\d{1,3})\b")
_RECENT_RE = re.compile(r"\bson\s+(\d{1,3})\s+gün")
_MONTH_RE = re.compile(r"\bbu\s+ay(?:\b|ki)")
_EMPTY_RE = re.compile(r"\bsto(?:ğu|k)\s+(?:biten|bitmiş|tükenen|kalmayan|olmayan)|\btüken(?:en|miş)\w*")
_DEBT_RE = re.compile(r"\bborcu\s+(?:olan|bulunan)|\bborçlu\w*")
_NOT_A_LIST_RE = re.compile(r"grafi[kğ]\w*|faiz\w*|ceza\w*|hesapla(?:ma|yan|sın)\w*|ortalama|yüzde|oranı")
_NEGATED_RE = re.compile(r"\b(?:olmayan|değil)\w*|\w+m[ae]y[ae]n\b|\w+m[ae]m[ıi]ş\w*")
_DATE_NAMES = ("bitis", "bitiş", "son", "vade", "teslim", "odeme", "ödeme", "due", "end", "expire", "tarih", "date")
_START_NAMES = ("kayit", "kayıt", "baslangic", "başlangıç", "giris", "giriş", "olustur", "created", "siparis", "sipariş", "satis", "satış", "tarih", "date")
_AMOUNT_NAMES = ("stok", "stock", "adet", "miktar", "quantity", "count", "kalan")
# a thing the words name fixes which field they mean
_CONCEPTS = ((r"\bsto(?:k|ğ)\w*|tüken", _AMOUNT_NAMES), (r"\bfiyat\w*|pahalı|ucuz|\btl\b|\blira|₺", ("fiyat", "ucret", "ücret", "price", "tutar")), (r"\bbor[cç]\w*", ("borc", "borç", "debt", "bakiye")))
_DATE_VALUE = re.compile(r"^\d{4}-\d{2}-\d{2}|^\d{1,2}\.\d{1,2}\.\d{4}$")


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


_ASCII = str.maketrans("çğıöşü", "cgiosu")


def stems(text: str) -> set[str]:
    return {word[:4].translate(_ASCII) for word in re.findall(r"[^\W\d_]{3,}", _low(text))}


def score(text: str, name: str, record: dict[str, Any]) -> int:
    """How much a list's name and fields share with the words of the screen."""
    words = stems(text)
    own = stems(re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", name))
    return 3 * len(words & own) + len(words & stems(" ".join(record)))


def best(text: str, records: dict[str, dict[str, Any]]) -> list[str]:
    return sorted(records, key=lambda name: -score(text, name, records[name]))


def _date_field(record: dict[str, Any], marks: tuple[str, ...]) -> str:
    dated = [k for k, v in record.items() if isinstance(v, str) and _DATE_VALUE.match(v)]
    return next((k for mark in marks for k in dated if mark in _low(k)), dated[0] if len(dated) == 1 else "")


def _amount_field(text: str, record: dict[str, Any]) -> str:
    low = _low(text)
    numbers = [k for k, v in record.items() if k.lower() != "id" and isinstance(v, int | float) and not isinstance(v, bool)]
    for pattern, marks in _CONCEPTS:
        if re.search(pattern, low):
            meant = [k for k in numbers if any(mark in _low(k) for mark in marks)]
            return meant[0] if meant else ""
    named = [k for k in numbers if stems(k) & stems(text)]
    usual = [k for k in numbers if any(mark in _low(k) for mark in _AMOUNT_NAMES)]
    for candidates in (named, usual, numbers):
        if len(candidates) == 1:
            return candidates[0]
    return ""


def _value(text: str) -> float:
    return float(text.replace(",", "."))


def _first(found: re.Match[str]) -> float:
    return _value(next(g for g in found.groups() if g))


def _dates(low: str) -> list[tuple[str, dict[str, Any], tuple[str, ...], str]]:
    found: list[tuple[str, dict[str, Any], tuple[str, ...], str]] = []
    if _NOT_PAST_RE.search(low):
        found.append(("notpast", {}, _DATE_NAMES, "__FIELD__ bugün ya da sonrası olan (gecikmemiş) kayıtlar."))
    elif _PAST_RE.search(low):
        found.append(("past", {}, _DATE_NAMES, "__FIELD__ bugünden önce olan kayıtlar."))
    elif _SOON_RE.search(low):
        found.append(("soon", {"value": _SOON_DAYS}, _DATE_NAMES, f"__FIELD__ bugünden itibaren {_SOON_DAYS} gün içinde olan kayıtlar."))
    if recent := _RECENT_RE.search(low):
        days = int(recent.group(1))
        found.append(("recent", {"value": days}, _START_NAMES, f"__FIELD__ son {days} gün içinde olan kayıtlar."))
    if _MONTH_RE.search(low):
        found.append(("month", {}, _START_NAMES, "__FIELD__ bu ay içinde olan kayıtlar."))
    return found


def _amounts(low: str) -> list[tuple[str, dict[str, Any], str]]:
    found: list[tuple[str, dict[str, Any], str]] = []
    negated = bool(_NEGATED_RE.search(low))
    if between := _BETWEEN_RE.search(low):
        a, b = sorted((_value(between.group(1)), _value(between.group(2))))
        return [("between", {"value": a, "value2": b}, f"__FIELD__ değeri {a:g} ile {b:g} arasında olan kayıtlar.")]
    if top := _TOP_RE.search(low):
        count = int(top.group(2))
        up = top.group(1) in ("pahalı", "yüksek", "çok")
        found.append(("top" if up else "bottom", {"value": count}, f"__FIELD__ değeri en {'yüksek' if up else 'düşük'} {count} kayıt."))
    if less := _LESS_RE.search(low):
        value = _first(less)
        op, said = ("ge", "en az") if negated else ("lt", "altında")
        found.append((op, {"value": value}, f"__FIELD__ değeri {value:g} {said} olan kayıtlar." if not negated else f"__FIELD__ değeri {said} {value:g} olan kayıtlar."))
    if more := _MORE_RE.search(low):
        value = _first(more)
        op = "le" if negated else "gt"
        found.append((op, {"value": value}, f"__FIELD__ değeri {'en çok ' + format(value, 'g') if negated else format(value, 'g') + ' üstünde'} olan kayıtlar."))
    if _EMPTY_RE.search(low):
        found.append(("le", {"value": 0}, "__FIELD__ değeri 0 olan (tükenen) kayıtlar."))
    if _DEBT_RE.search(low):
        found.append(("gt", {"value": 0}, "__FIELD__ değeri 0'dan büyük (borcu olan) kayıtlar."))
    return found


def rule_of(text: str, records: dict[str, dict[str, Any]]) -> tuple[str, dict[str, Any]] | None:
    """(list name, rule) when the words ask for a filter whose meaning and field are both certain."""
    low = _low(text)
    if _NOT_A_LIST_RE.search(low):
        return None
    dates, amounts = _dates(low), _amounts(low)
    if len(dates) + len(amounts) != 1:
        return None
    understood = dates[0][0] in ("notpast",) if dates else amounts[0][0] in ("ge", "le")
    if _NEGATED_RE.search(low) and not understood:
        return None  # a negation this code does not know would turn the filter the wrong way round
    for name in best(text, records):
        record = records[name]
        if dates:
            op, extra, marks, says = dates[0]
            field = _date_field(record, marks)
        else:
            op, extra, says = amounts[0]
            field = _amount_field(text, record)
        if field:
            return name, {"op": op, "field": field, "says": says, **extra}
    return None
