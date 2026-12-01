"""The shipped reminder: it counts, keeps its history, reminds, and uses the phone's alarm in the Android package."""

import pytest

import capability
import reminder_app

pytestmark = pytest.mark.integration

_ASK = "Android için su içme hatırlatan bir mobil uygulama yap"


def test_the_request_gets_the_reminder_and_no_false_limits(tmp_path):
    assert reminder_app.wants(_ASK) and not reminder_app.wants("randevu hatırlatma servisi yaz")
    for name, text in reminder_app.files(_ASK).items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert capability.NOT_A_PHONE_APP not in capability.before(_ASK)
    assert not any("hatırlat" in note.lower() and "ÇALIŞMIYOR" in note for note in capability.after(_ASK, tmp_path))


@pytest.mark.parametrize("phone", [False, True])
def test_it_counts_and_reminds(tmp_path, phone):
    sync_api = pytest.importorskip("playwright.sync_api")
    for name, text in reminder_app.files(_ASK).items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    with sync_api.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        if phone:
            page.add_init_script("window.calls = []; window.AndroidBridge = { remind: (m, t) => calls.push([m, t]), cancel: () => calls.push('cancel') };")
        else:
            page.clock.install()
        page.goto((tmp_path / "index.html").resolve().as_uri())
        page.click("#add")
        page.click("#add")
        page.click("#undo")
        assert page.inner_text("#count") == "1"
        page.reload()
        assert page.inner_text("#count") == "1"
        page.fill("#every", "5")
        page.click("#start")
        assert "15 ile 720" in page.inner_text("#status")
        page.fill("#every", "30")
        page.click("#start")
        if phone:
            page.click("#stop")
            assert page.evaluate("calls") == [[30, "Su içme zamanı."], "cancel"]
        else:
            page.wait_for_function("document.getElementById('status').textContent.includes('yalnız bu sayfa')")
            page.clock.run_for(31 * 60 * 1000)
            assert page.inner_text("#status") == "Su içme zamanı."
        assert not errors
        browser.close()
