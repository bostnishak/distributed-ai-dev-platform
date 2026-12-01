"""The shipped chess, candy matching and obstacle course games: the rules are right and they can be played."""

import pytest

import assistant_cad_cnc
import capability
import game_templates
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration

# positions whose move counts are published to check chess programs
_PERFT = (
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 4, 197281),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 3, 97862),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 4, 43238),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 3, 9467),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 3, 62379),
)


def test_the_requests_reach_their_game():
    assert game_templates.which("candy crush gibi 3 levelli basit şeker patlatma oyunu istiyorum") == "match"
    assert game_templates.which("temple run gibi üstten alttan engelleri olan koşan bir adamın parkuru gibi bir oyun") == "runner"
    assert game_templates.which("bana hemen satranç oluştur arkadaşımla ya da yapay zekaya karşı oynayacağım") == "chess"
    for other in ("satranç kulübü sitesi yap", "3d temple run yap", "koşu programı yap", "python ile satranç oyunu yaz"):
        assert game_templates.which(other) == "", other
    assert capability.before("iki kişi oynayabileceğimiz satranç oyunu yap") == []


def test_a_chat_message_asking_for_a_game_is_a_build_request():
    for wish in ("candy crush gibi 3 levelli basit şeker patlatma oyujnu istiyorum", "temple run gibi üstnden altından engelleri olan koşan bi adamın parkuru gibi bir oyun  istiyorum",
                 "bana hemen satranç oluştur arkadşımla ya da yapay zekaya karşı oynicam"):
        assert assistant_cad_cnc.is_project_build_request(wish, None), wish
    assert not assistant_cad_cnc.is_project_build_request("satranç oyunu nasıl yapılır", None)


def _open(driver, tmp_path, name, files):
    (tmp_path / "index.html").write_text(load_prompt(f"game_{name}.html.txt"), encoding="utf-8")
    for target, source in files:
        (tmp_path / target).write_text(load_prompt(source), encoding="utf-8")
    (tmp_path / "styles.css").write_text(load_prompt("game_snake.css.txt"), encoding="utf-8")
    browser = driver.chromium.launch()
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return browser, page, errors


def _chess(driver, tmp_path):
    return _open(driver, tmp_path, "chess", (("rules.js", "game_chess_rules.js.txt"), ("game.js", "game_chess.js.txt")))


def _click(page, *squares):
    for square in squares:
        page.click(f"#board button[aria-label^='{square} ']")


def test_chess_moves_match_the_published_counts(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser, page, errors = _chess(driver, tmp_path)
        page.goto((tmp_path / "index.html").resolve().as_uri())
        for fen, depth, count in _PERFT:
            assert page.evaluate("([f, d]) => ChessRules.perft(ChessRules.fromFen(f), d)", [fen, depth]) == count, fen
        assert not errors
        browser.close()


def test_chess_two_players_mate_and_undo(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser, page, errors = _chess(driver, tmp_path)
        page.goto((tmp_path / "index.html").resolve().as_uri())
        page.select_option("#mode", "two")
        _click(page, "e2", "e5")  # not a pawn move
        assert "beyazda" in page.inner_text("#status")
        _click(page, "f2", "f3", "e7", "e5", "g2", "g4", "d8", "h4")
        assert "Şah mat: siyah kazandı" in page.inner_text("#status")
        page.click("#undo")
        assert "siyahta" in page.inner_text("#status") and not errors
        browser.close()


def test_chess_computer_answers_and_takes_a_mate_in_one(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser, page, errors = _chess(driver, tmp_path)
        page.goto((tmp_path / "index.html").resolve().as_uri())
        _click(page, "e2", "e4")
        page.wait_for_function("document.getElementById('status').textContent.includes('beyazda')", timeout=20000)
        assert len(page.inner_text("#moves").split()) == 3
        mate = page.evaluate("() => { const m = ChessRules.choose(ChessRules.fromFen('6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1'), 2); return ChessRules.name(m.from) + ChessRules.name(m.to); }")
        assert mate == "a1a8"
        page.select_option("#side", "b")  # the computer opens
        page.wait_for_function("document.getElementById('status').textContent.includes('siyahta')", timeout=20000)
        assert not errors
        browser.close()


def test_candy_levels_can_be_played_to_the_end(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser, page, errors = _open(driver, tmp_path, "match3", (("game.js", "game_match3.js.txt"),))
        page.add_init_script("let s = 7; Math.random = () => (s = (s * 16807) % 2147483647) / 2147483647;")
        page.clock.install()
        page.goto((tmp_path / "index.html").resolve().as_uri())
        for level in (1, 2, 3):
            assert page.inner_text("#level") == str(level)
            for _move in range(25):
                if "tamam" in page.inner_text("#status") or "Tebrikler" in page.inner_text("#status"):
                    break
                page.click("#hint")
                first, second = page.locator(".candy.hint").all()
                first.click()
                second.click()
                page.clock.run_for(8000)
            assert ("tamam" if level < 3 else "Tebrikler") in page.inner_text("#status"), (level, page.inner_text("#score"))
            if level < 3:
                page.click("#next")
        assert not errors
        browser.close()


_AUTOPILOT = """setInterval(() => {
  const canvas = document.getElementById('course');
  const [kind, far] = (canvas.dataset.next || '').split(' ');
  const press = (type, key) => document.dispatchEvent(new KeyboardEvent(type, { key }));
  if (kind === 'ground' && Number(far) < 80 && Number(far) > 0 && canvas.dataset.pose !== 'jump') press('keydown', 'ArrowUp');
  if (kind === 'above' && Number(far) < 110) press('keydown', 'ArrowDown'); else press('keyup', 'ArrowDown');
}, 16);"""


def test_the_course_ends_a_runner_who_does_nothing_and_lets_a_careful_one_through(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser, page, errors = _open(driver, tmp_path, "runner", (("game.js", "game_runner.js.txt"),))
        page.add_init_script("let s = 11; Math.random = () => (s = (s * 16807) % 2147483647) / 2147483647;")
        page.clock.install()
        page.goto((tmp_path / "index.html").resolve().as_uri())
        page.click("#start")
        page.clock.run_for(15000)
        assert "Engele takıldın" in page.inner_text("#status")
        page.evaluate(_AUTOPILOT)
        page.click("#again")
        page.clock.run_for(45000)
        assert "Koşuyorsun" in page.inner_text("#status"), (page.inner_text("#status"), page.inner_text("#score"))
        assert int(page.inner_text("#score")) > 500 and not errors
        browser.close()


def test_chess_asks_what_a_pawn_becomes_and_every_button_is_wired(tmp_path):
    import shortcut_audit

    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser, page, errors = _chess(driver, tmp_path)
        page.goto((tmp_path / "index.html").resolve().as_uri())
        assert shortcut_audit.unwired(page) == []
        page.select_option("#mode", "two")
        _click(page, "a2", "a4", "b7", "b5", "a4", "b5", "a7", "a6", "b5", "a6", "c8", "b7", "a6", "b7", "h7", "h6", "b7", "a8")
        page.click("#promotion button[data-piece='n']")
        assert page.locator("#board button[aria-label='a8 Beyaz at']").count() == 1 and not errors
        browser.close()


def test_the_preview_link_gives_the_page_its_own_files_only(client, tmp_path):
    import config

    folder = config.WORKSPACES_DIR / "oyun-onizleme"
    folder.mkdir(parents=True)
    (folder / "index.html").write_text("<!doctype html><head></head><script src='game.js'></script>", encoding="utf-8")
    (folder / "game.js").write_text("1", encoding="utf-8")
    base = "/api/studio/workspaces/oyun-onizleme/preview/"
    sent = client.get(base + "index.html", follow_redirects=False)
    keyed = sent.headers["location"]
    assert sent.status_code == 307 and "/preview/~" in keyed
    script = client.get(keyed.rsplit("/", 1)[0] + "/game.js")
    assert script.status_code == 200 and script.headers["cross-origin-resource-policy"] == "cross-origin"
    assert client.get(base + "game.js").headers["cross-origin-resource-policy"] == "same-origin"
    assert client.get(base + "~000000000000000000000000/game.js").status_code == 404
