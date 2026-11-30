"""Filters are computed by fixed code, and the stand-in screen really works."""

import json
from datetime import date, timedelta

import pytest

import panel_check
import panel_templates
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration

_MEMBERS = {"uyeler": {"id": 1, "ad": "Ali", "bitisTarihi": "2026-01-01", "kayitTarihi": "2025-01-01", "fiyat": 500}}
_BOOKS = {"kitaplar": {"id": 1, "ad": "Nutuk", "stok": 2, "fiyat": 90, "yil": 1927}, "yazarlar": {"id": 1, "ad": "X"}}


@pytest.mark.parametrize(("said", "records", "wanted"), [
    ("ödemesi geciken üyeleri listeleyen sayfa", _MEMBERS, ("uyeler", "past", "bitisTarihi")),
    ("üyeliği bitecek olanlar", _MEMBERS, ("uyeler", "soon", "bitisTarihi")),
    ("süresi dolmuş üyelikler", _MEMBERS, ("uyeler", "past", "bitisTarihi")),
    ("stoğu 3'ten az olan kitaplar", _BOOKS, ("kitaplar", "lt", "stok")),
    ("fiyatı 100'den fazla kitaplar", _BOOKS, ("kitaplar", "gt", "fiyat")),
    ("stoğu 5 altında olanlar", _BOOKS, ("kitaplar", "lt", "stok")),
])
def test_the_rule_is_read_from_the_words(said, records, wanted):
    name, rule = panel_templates.rule_of(said, records)
    assert (name, rule["op"], rule["field"]) == wanted


@pytest.mark.parametrize("said", ["üye listesi", "5'ten az olanlar ve gecikenler", "geciken siparişler"])
def test_nothing_is_guessed(said):
    assert panel_templates.rule_of(said, {"urunler": {"id": 1, "ad": "a", "en": 3, "boy": 4}}) is None


_PAGE = """<!doctype html><meta charset="utf-8"><body><header><nav><button type="button">Geciken</button></nav><button type="button" id="reset">Sıfırla</button></header><main><section hidden></section></main>
<script src="js/ui.js"></script><script src="js/data.js"></script><script src="js/screen0.js"></script></body>"""


def _app(tmp_path, records):
    (tmp_path / "js").mkdir()
    (tmp_path / "index.html").write_text(_PAGE, encoding="utf-8")
    (tmp_path / "js" / "ui.js").write_text(load_prompt("panel_ui.js.txt"), encoding="utf-8")
    (tmp_path / "js" / "data.js").write_text("App.data = " + json.dumps({"uyeler": records}, ensure_ascii=False) + ";", encoding="utf-8")


def _shown(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.goto((tmp_path / "index.html").resolve().as_uri())
        page.wait_for_timeout(500)
        names = [cell.strip() for cell in page.locator("tbody tr td:first-child").all_inner_texts()]
        browser.close()
    return names


def test_the_overdue_screen_shows_exactly_the_overdue_ones(tmp_path):
    today = date.today()
    members = [{"id": n, "ad": name, "bitisTarihi": (today + timedelta(days=days)).isoformat()} for n, (name, days) in
               enumerate([("Dün", -1), ("Eski", -400), ("Bugün", 0), ("Yarın", 1)])]
    _app(tmp_path, members)
    assert "platform hesaplıyor" in panel_templates.filtered(tmp_path, 0, "Geciken Üyeler")
    assert sorted(_shown(tmp_path)) == ["Dün", "Eski"]


def test_the_stand_in_screen_adds_and_deletes(tmp_path):
    _app(tmp_path, [{"id": n, "ad": f"Üye {n}", "plan": "A" if n % 2 else "B", "ucret": 100} for n in range(6)])
    (tmp_path / "js" / "screen0.js").write_text(panel_templates.stand_in(tmp_path, 0, "Üyeler", "üye listesi"), encoding="utf-8")
    assert panel_check.screen(tmp_path, 0, {"satir": 5, "form": 2, "grafik": 1}) == []


def test_a_screen_that_only_mentions_overdue_ones_keeps_its_content(tmp_path):
    _app(tmp_path, [{"id": 1, "ad": "A", "bitisTarihi": "2026-01-01"}])
    assert panel_templates.filtered(tmp_path, 0, "Üye Listesi") == "" and not (tmp_path / "js" / "screen0.js").exists()
