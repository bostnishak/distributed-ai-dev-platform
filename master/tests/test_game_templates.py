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


def test_a_speed_request_is_applied_without_a_model(tmp_path):
    (tmp_path / "game.js").write_text(load_prompt("game_snake.js.txt"), encoding="utf-8")
    said = game_templates.revise(tmp_path, "yılan biraz daha hızlansın her yem yediğinde ve duraklatma tuşu ekle")
    assert "Duraklatma zaten var" in said and "const STEP_MS = 10;" in (tmp_path / "game.js").read_text(encoding="utf-8")
    assert game_templates.revise(tmp_path, "yılanın rengi mavi olsun") == ""


def test_the_sandbox_page_check_can_draw_on_a_canvas(tmp_path):
    import workspace_docker
    import workspace_web

    if not workspace_docker.available():
        pytest.skip("Docker yok")
    for name, prompt in (("index.html", "game_snake.html.txt"), ("game.js", "game_snake.js.txt"), ("styles.css", "game_snake.css.txt")):
        (tmp_path / name).write_text(load_prompt(prompt), encoding="utf-8")
    result = workspace_web.probe(tmp_path)
    if result is None:
        pytest.skip("jsdom yok")
    assert result["errors"] == []


def test_the_3d_race_renders_steers_and_crashes(tmp_path):
    import shutil

    import asset_vault

    sync_api = pytest.importorskip("playwright.sync_api")
    three = asset_vault.source() / "three" / "build" / "three.min.js"
    if not three.is_file():
        pytest.skip("three.js kasada yok (python scripts/vendor_fetch.py --libs-only)")
    assert game_templates.which("tarayıcıda 3 boyutlu araba yarışı oyunu yap") == "race" and not game_templates.which("3 boyutlu uzay oyunu")
    (tmp_path / "vendor" / "three" / "build").mkdir(parents=True)
    shutil.copyfile(three, tmp_path / "vendor" / "three" / "build" / "three.min.js")
    for name, prompt in (("index.html", "game_race.html.txt"), ("game.js", "game_race.js.txt"), ("styles.css", "game_snake.css.txt")):
        (tmp_path / name).write_text(load_prompt(prompt), encoding="utf-8")
    with sync_api.sync_playwright() as driver:
        browser = driver.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("let n = 0; Math.random = () => 0.5;")  # every car comes in the middle lane
        page.goto((tmp_path / "index.html").resolve().as_uri())
        page.wait_for_timeout(500)
        assert page.locator("#stage canvas").count() == 1
        page.keyboard.press("p")
        page.click("#start")
        page.wait_for_function("document.getElementById('status').textContent.includes('Çarptın')", timeout=60000)
        assert int(page.inner_text("#best")) > 0
        page.click("#again")
        page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(7000)
        assert "sürüyor" in page.inner_text("#status") and not errors, (page.inner_text("#status"), errors)
        browser.close()
