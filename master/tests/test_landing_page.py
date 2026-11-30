"""The presentation page works on a phone and a desktop, filters its list, checks its form and invents no facts."""

import pytest

import landing_page
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration

_DATA = {"name": "Köşe Kahve", "tagline": "Taze kahve", "about": "Küçük bir dükkan.", "section": "Menü",
         "items": [{"category": "Kahve", "name": "Filtre", "description": "Sade"}, {"category": "Tatlı", "name": "Kurabiye", "description": "Ev yapımı"}]}


def test_which_requests_get_the_page():
    assert landing_page.wants("kahve dükkanım için tek sayfalık tanıtım sitesi yap: menü, çalışma saatleri, iletişim formu")
    assert not landing_page.wants("e ticaret sitesi, sepet olsun") and not landing_page.wants("tanıtım sayfası olan bir api servisi")


def test_only_the_users_facts_are_shown():
    blank = landing_page.page(_DATA, "kahve dükkanı tanıtım sitesi")
    assert blank.count("[doldurun]") >= 6
    given = landing_page.page(_DATA, "tanıtım sitesi, telefon 0532 000 00 00, saatler 08:00-22:00")
    assert "0532 000 00 00" in given and "08:00-22:00" in given


def test_the_page_works(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    (tmp_path / "index.html").write_text(landing_page.page(_DATA, "tanıtım sitesi"), encoding="utf-8")
    (tmp_path / "styles.css").write_text(load_prompt("landing.css.txt"), encoding="utf-8")
    (tmp_path / "app.js").write_text(load_prompt("landing.js.txt"), encoding="utf-8")
    with sync_api.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 375, "height": 800})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((tmp_path / "index.html").resolve().as_uri())
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not page.locator("nav").is_visible()
        page.click("#menu-toggle")
        assert page.locator("nav").is_visible()
        page.click("nav a[href='#items']")
        page.click("button[data-filter='Tatlı']")
        assert page.locator(".card:visible").count() == 1
        page.click("#contact-form button")
        assert "Adını yaz" in page.inner_text("#form-status")
        page.fill("input[name=name]", "Ece")
        page.fill("input[name=email]", "ece@ornek.com")
        page.fill("textarea[name=message]", "Merhaba, rezervasyon")
        page.click("#contact-form button")
        assert "Teşekkürler" in page.inner_text("#form-status") and not errors
        browser.close()
