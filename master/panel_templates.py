"""The screens the platform writes itself: date and amount filters, and the stand-in for a screen the model cannot write.

A filter such as "gecikenler" or "stoğu 3'ten az olanlar" is easy to get backwards and a browser check cannot tell: the
page opens either way. So the rule is read from the words by fixed code, the screen comes from a tested template, and
the rule is written on the page. When the words do not settle the field, nothing is guessed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from prompt_loader import load_prompt

_SOON_DAYS = 30
_PAST_RE = re.compile(r"gecik\w*|\b(?:süresi|tarihi|vadesi|günü)\s+(?:geç(?:miş|en)\w*|dol(?:muş|an)\w*|biten\w*|bitmiş\w*)")
_SOON_RE = re.compile(r"yaklaşan\w*|\b(?:süresi|tarihi|vadesi|üyeliği)\s+(?:dolacak|bitecek|dolmak üzere|bitmek üzere)\w*|yakında\s+(?:bitecek|dolacak)\w*")
_NUMBER = r"(\d+(?:[.,]\d+)?)"
_LESS_RE = re.compile(rf"{_NUMBER}\s*['\u2019]?\s*(?:d[ae]n|t[ae]n)?\s+(?:daha\s+)?(?:az|düşük|küçük)\w*|{_NUMBER}\s*['\u2019]?\s*(?:[ıiuü]n)?\s+alt(?:ında|ındaki|ına)")
_MORE_RE = re.compile(rf"{_NUMBER}\s*['\u2019]?\s*(?:d[ae]n|t[ae]n)\s+(?:daha\s+)?(?:fazla|çok|yüksek|büyük|pahalı)\w*|{_NUMBER}\s*['\u2019]?\s*(?:[ıiuü]n)?\s+(?:üzerinde|üstünde)\w*")
_DATE_NAMES = ("bitis", "bitiş", "son", "vade", "teslim", "odeme", "ödeme", "due", "end", "expire", "tarih", "date")
_AMOUNT_NAMES = ("stok", "stock", "adet", "miktar", "quantity", "count", "kalan")
_DATE_VALUE = re.compile(r"^\d{4}-\d{2}-\d{2}|^\d{1,2}\.\d{1,2}\.\d{4}$")
# what a screen computes or filters on its own: a browser check cannot tell whether that is right
_COMPUTES_RE = re.compile(r"hesapla\w*|ortalama|toplam|süz\w*|filtre\w*|sırala\w*|oran\w*|yüzde|en (?:çok|az|yüksek|düşük)|gecik\w*|yaklaşan")


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def _stems(text: str) -> set[str]:
    return {word[:4] for word in re.findall(r"[^\W\d_]{3,}", _low(text))}


def _score(text: str, name: str, record: dict[str, Any]) -> int:
    """How much a list's name and fields share with the words of the screen."""
    words = _stems(text)
    own = _stems(re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", name))
    return 3 * len(words & own) + len(words & _stems(" ".join(record)))


def _best(text: str, records: dict[str, dict[str, Any]]) -> list[str]:
    return sorted(records, key=lambda name: -_score(text, name, records[name]))


def _date_field(record: dict[str, Any]) -> str:
    dated = [k for k, v in record.items() if isinstance(v, str) and _DATE_VALUE.match(v)]
    return next((k for mark in _DATE_NAMES for k in dated if mark in _low(k)), dated[0] if len(dated) == 1 else "")


def _amount_field(text: str, record: dict[str, Any]) -> str:
    numbers = [k for k, v in record.items() if k.lower() != "id" and isinstance(v, int | float) and not isinstance(v, bool)]
    named = [k for k in numbers if _stems(k) & _stems(text)]
    usual = [k for k in numbers if any(mark in _low(k) for mark in _AMOUNT_NAMES)]
    for candidates in (named, usual, numbers):
        if len(candidates) == 1:
            return candidates[0]
    return ""


def rule_of(text: str, records: dict[str, dict[str, Any]]) -> tuple[str, dict[str, Any]] | None:
    """(list name, rule) when the words ask for a filter whose meaning and field are both certain."""
    low = _low(text)
    amount = _LESS_RE.search(low), _MORE_RE.search(low)
    dated = "past" if _PAST_RE.search(low) else "soon" if _SOON_RE.search(low) else ""
    if bool(dated) + any(amount) != 1:
        return None
    for name in _best(text, records):
        record = records[name]
        if dated and (field := _date_field(record)):
            says = "__FIELD__ bugünden önce olan kayıtlar." if dated == "past" else f"__FIELD__ bugünden itibaren {_SOON_DAYS} gün içinde olan kayıtlar."
            return name, {"op": dated, "field": field, "value": _SOON_DAYS, "says": says}
        if any(amount) and (field := _amount_field(text, record)):
            found, op = (amount[0], "lt") if amount[0] else (amount[1], "gt")
            value = float(next(g for g in found.groups() if g).replace(",", "."))
            return name, {"op": op, "field": field, "value": value, "says": f"__FIELD__ değeri {value:g} {'altında' if op == 'lt' else 'üstünde'} olan kayıtlar."}
    return None


def screen_code(index: int, title: str, list_name: str, rule: dict[str, Any] | None = None) -> str:
    config = json.dumps({"title": title, "list": list_name, "rule": rule}, ensure_ascii=False)
    return load_prompt("panel_records.js.txt").replace("__INDEX__", str(index)).replace("__CONFIG__", config)


def records_of(ws_dir: Path) -> dict[str, dict[str, Any]]:
    """{list name: its first record} of the app's data."""
    import panel_check

    found = panel_check.records(ws_dir)
    return found if isinstance(found, dict) else {}


def filtered(ws_dir: Path, index: int, title: str, request: str = "") -> str:
    """Write the screen when it is nothing but a certain filter; what to tell the user, or "".

    Only the page's name, or the request for this very page, can say so. A longer screen description that merely
    mentions "geciken" among other things must keep the rest of its content.
    """
    words = f"{title} {request}".strip()
    if rule_of(words, {"x": {"tarih": "2026-01-01", "stok": 1}}) is None:  # the words alone ask for no filter
        return ""
    matched = rule_of(words, records_of(ws_dir))
    if matched is None:
        return ""
    name, rule = matched
    (ws_dir / "js" / f"screen{index}.js").write_text(screen_code(index, title, name, rule), encoding="utf-8")
    return f"\"{title}\" sayfasındaki süzmeyi model yazmadı, platform hesaplıyor: {rule['says'].replace('__FIELD__', rule['field'])} (liste: {name}). Kural sayfada da yazıyor."


def stand_in(ws_dir: Path, index: int, title: str, text: str) -> str:
    """The working record screen for a screen the model could not write."""
    records = records_of(ws_dir)
    name = next(iter(_best(f"{title} {text}", records)), "")
    return screen_code(index, title, name)


def unchecked(title: str, text: str) -> str:
    """The warning for a model-written screen that computes something."""
    if not _COMPUTES_RE.search(_low(f"{title} {text}")):
        return ""
    return f"Not: \"{title}\" sayfasındaki hesap ya da süzme mantığı otomatik doğrulanamıyor; bildiğin bir kayıtla kontrol et."
