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

import panel_rules
from prompt_loader import load_prompt

# what a screen computes or filters on its own: a browser check cannot tell whether that is right
_COMPUTES_RE = re.compile(r"hesapla\w*|ortalama|toplam|süz\w*|filtre\w*|sırala\w*|oran\w*|yüzde|en (?:çok|az|yüksek|düşük)|gecik\w*|yaklaşan")


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


rule_of = panel_rules.rule_of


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
    if rule_of(words, {"x": {"tarih": "2026-01-01", "stok": 1, "fiyat": 1, "borc": 1}}) is None:  # the words alone ask for no filter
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
    name = next(iter(panel_rules.best(f"{title} {text}", records)), "")
    return screen_code(index, title, name)


def unchecked(title: str, text: str) -> str:
    """The warning for a model-written screen that computes something."""
    if not _COMPUTES_RE.search(_low(f"{title} {text}")):
        return ""
    return f"Not: \"{title}\" sayfasındaki hesap ya da süzme mantığı otomatik doğrulanamıyor; bildiğin bir kayıtla kontrol et."
