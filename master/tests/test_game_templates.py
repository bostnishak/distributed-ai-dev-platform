"""The snake game the platform ships: it starts, eats, speeds up, pauses and keeps the best score."""

import pytest

import game_templates
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration


def test_only_a_browser_snake_game_gets_the_template():
    assert game_templates.wants("tarayıcıda oynanan bir yılan oyunu yap, skor ve en yüksek skor olsun")
    assert not game_templates.wants("pygame ile yılan oyunu yap") and not game_templates.wants("yılanlar hakkında oyun")


def test_the_game_plays(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    (tmp_path / "index.html").write_text(load_prompt("game_snake.html.txt"), encoding="utf-8")
    (tmp_path / "game.js").write_text(load_prompt("game_snake.js.txt"), encoding="utf-8")
    (tmp_path / "styles.css").write_text(load_prompt("game_snake.css.txt"), encoding="utf-8")
    with sync_api.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.clock.install()
        page.goto((tmp_path / "index.html").resolve().as_uri())
        picture = lambda: page.evaluate("document.getElementById('board').toDataURL()")  # noqa: E731
        first = picture()
        page.keyboard.press("ArrowDown")
        page.clock.run_for(500)
        moved = picture()
        assert moved != first
        page.keyboard.press("Space")
        paused = picture()
        page.clock.run_for(2000)
        assert picture() == paused and "Duraklatıldı" in page.inner_text("#status")
        page.keyboard.press("Space")
        page.clock.run_for(20000)  # straight into the wall
        assert "Oyun bitti" in page.inner_text("#status")
        page.click("#again")
        assert "sürüyor" in page.inner_text("#status") and page.inner_text("#score") == "0" and not errors
        browser.close()
