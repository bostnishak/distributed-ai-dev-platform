"""The cart flow of a shop really works: add, change the quantity, order."""

import json

import pytest

import panel_check
import panel_shop
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration

_SCREENS = (("Ürünler", "ürün kartları"), ("Sepet", "sepet ve sipariş formu"))
_PAGE = """<!doctype html><meta charset="utf-8"><body><header><nav><button type="button">Ürünler</button><button type="button">Sepet</button></nav><button type="button" id="reset">Sıfırla</button></header>
<main><section hidden></section><section hidden></section></main><script src="js/ui.js"></script><script src="js/data.js"></script><script src="js/screen0.js"></script><script src="js/screen1.js"></script></body>"""


def _app(tmp_path):
    (tmp_path / "js").mkdir()
    (tmp_path / "index.html").write_text(_PAGE, encoding="utf-8")
    (tmp_path / "js" / "ui.js").write_text(load_prompt("panel_ui.js.txt"), encoding="utf-8")
    products = [{"id": 1, "ad": "Atkı", "fiyat": 150}, {"id": 2, "ad": "Bere", "fiyat": 90.5}]
    (tmp_path / "js" / "data.js").write_text("App.data = " + json.dumps({"urunler": products}, ensure_ascii=False) + ";", encoding="utf-8")
    for index in range(2):
        assert "platformun sınanmış" in panel_shop.built(tmp_path, _SCREENS, index)


def test_only_a_shop_with_a_cart_page_gets_the_templates():
    assert panel_shop.view_of(_SCREENS, 0) == "products" and panel_shop.view_of(_SCREENS, 1) == "cart"
    assert panel_shop.view_of((("Ürünler", ""), ("Raporlar", "")), 0) == ""
    home = (("Ana Sayfa", "ürün kartı (ad, fiyat, sepete ekle)"), ("Ürün Detayı", "tablo"), ("Sepet", "toplam"))
    assert [panel_shop.view_of(home, i) for i in range(3)] == ["products", "", "cart"]
    assert panel_shop.view_of((("Ürünler", ""), ("Sepet", ""), ("Sipariş Onayı", "tablo")), 2) == "orders"


def test_a_product_goes_into_the_cart_and_becomes_an_order(tmp_path):
    _app(tmp_path)
    assert panel_check.screen(tmp_path, 0, {}) == [] and panel_check.screen(tmp_path, 1, {}) == []
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((tmp_path / "index.html").resolve().as_uri())
        page.locator("nav button").nth(0).click()
        add = page.get_by_role("button", name="Sepete Ekle")
        add.nth(0).click()
        add.nth(0).click()
        add.nth(1).click()
        page.locator("nav button").nth(1).click()
        cart = page.locator("main section:visible")
        assert "390,50 TL" in cart.inner_text()
        cart.get_by_role("button", name="Azalt").nth(0).click()
        assert "240,50 TL" in cart.inner_text()
        cart.locator("input[name=ad]").fill("Ece Demir")
        cart.locator("input[name=telefon]").fill("abc")
        cart.locator("input[name=adres]").fill("Merkez Mah. 1. Sokak No 2")
        cart.get_by_role("button", name="Siparişi gönder").click()
        assert "geçerli bir telefon numarası" in cart.inner_text()
        cart.locator("input[name=telefon]").fill("0532 000 00 00")
        cart.get_by_role("button", name="Siparişi gönder").click()
        page.wait_for_timeout(300)
        text = page.locator("main section:visible").inner_text()
        assert "Sepet boş" in text and "1 x Atkı, 1 x Bere" in text and not errors
        browser.close()
