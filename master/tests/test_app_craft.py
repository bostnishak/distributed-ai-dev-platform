"""Games, apps and animations are written by the model, tried in a real browser, repaired and judged honestly."""

import asyncio

import pytest

import app_craft
import assistant_cad_cnc
import craft_check
import flowchart_studio
import game_templates
import page_patch
import project_flow
import service_craft

pytestmark = pytest.mark.integration

_BROKEN = "<!doctype html><html><body><button>Başlat</button><script>nothing();</script></body></html>"
_GAME = """<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body style="margin:0;background:#111">
<button id="go">Başlat</button><canvas id="c" width="300" height="200"></canvas><script>
const paint = document.getElementById('c').getContext('2d'); let on = false, x = 0;
document.getElementById('go').addEventListener('click', () => { on = true; });
function frame() { paint.fillStyle = '#000'; paint.fillRect(0, 0, 300, 200); paint.fillStyle = on ? '#0f0' : '#08f'; paint.fillRect(x, 80, 60, 60); if (on) x = (x + 3) % 240; requestAnimationFrame(frame); }
frame();
</script></body></html>"""


def test_what_the_model_is_asked_to_write():
    assert app_craft.kind("tarayıcıda oynanan bir tetris oyunu yap") == "game"
    assert app_craft.kind("hesap makinesi uygulaması yap") == "calculator"
    assert app_craft.kind("web sitesine animasyonlu bir giriş ekranı yapıcam") == "animation"
    assert app_craft.kind("3 boyutlu dönen güneş sistemi yap") == "scene"
    for other in ("randevu servisi API yap", "python ile yılan oyunu yaz", "satranç kulübü sitesi yap", "koşu programı yap", "kahve dükkanı tanıtım sitesi"):
        assert app_craft.kind(other) == "", other
    assert assistant_cad_cnc.is_project_build_request("web sitem için animasyonlu giriş ekranı yapıcam", None)
    assert not game_templates.enabled()


def test_the_page_is_taken_out_of_the_answer():
    assert app_craft.extract("İşte:\n```html\n<!DOCTYPE html><html></html>\n```\nbitti").startswith("<!DOCTYPE html>")
    assert app_craft.extract("```html\n<!doctype html><html><body>yarım") == ""


def _check(tmp_path, html, kind):
    pytest.importorskip("playwright.sync_api")
    (tmp_path / "index.html").write_text(html, encoding="utf-8")
    return craft_check.problems((tmp_path / "index.html").resolve().as_uri(), kind)


def test_a_broken_page_is_reported_and_a_working_one_is_not(tmp_path):
    assert any("nothing is not defined" in line for line in _check(tmp_path, _BROKEN, "game"))
    assert _check(tmp_path, _GAME, "game") == []


def test_a_calculator_is_tried_with_sums(tmp_path):
    wrong = """<!doctype html><html><body><input id="s"><button>7</button><button>8</button><button>x</button><button>=</button><script></script></body></html>"""
    assert any("yanlış" in line for line in _check(tmp_path, wrong, "calculator"))


def test_faults_go_back_to_the_model_until_the_page_works(tmp_path, monkeypatch):
    answers = [_BROKEN, _GAME, _GAME]
    asked = []

    async def fake_ask(model, system, user, picture=None):
        asked.append(user)
        return "```html\n" + answers[len(asked) - 1] + "\n```"

    monkeypatch.setattr(app_craft, "ask", fake_ask)
    monkeypatch.setattr(app_craft, "tried", lambda ws_dir, wanted: _check(ws_dir, (ws_dir / "index.html").read_text(encoding="utf-8"), wanted))

    async def run():
        return [e async for e in app_craft.craft(tmp_path, "oyun yap", "game", "sahte")]

    events = asyncio.run(run())
    assert events[-1]["problems"] == [] and events[-1]["rounds"] == 2 and "nothing is not defined" in asked[1]
    assert "DENENDİ" in app_craft.verdict(events[-1], "sahte")[0]


def test_a_change_to_a_model_written_page_goes_through_the_same_loop(monkeypatch, tmp_path):
    import workspace_builder as wb

    seen = []

    async def fake(ws_dir, instruction, model_override):
        seen.append(instruction)
        yield {"type": "done"}

    async def old(ws_id, instruction, model_override=None):
        yield {"type": "status", "message": "old"}

    monkeypatch.setattr(app_craft, "stream_change", fake)
    monkeypatch.setattr(wb, "safe_workspace_dir", lambda ws_id: tmp_path)
    monkeypatch.setattr(wb, "load_workspace_meta", lambda ws_dir: {"crafted": True})
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")

    async def run():
        return [event async for event in app_craft.takes_over(old)("x", "d\u00fczelt")]

    assert asyncio.run(run()) == [{"type": "done"}]
    assert seen == ["d\u00fczelt"]


def test_a_repair_given_as_pieces_changes_only_those_lines():
    page = "<html>\n  <script>\n    let a = null;\n    a.go();\n  </script>\n</html>"
    answer = "<<<<<<< ARA\nlet a = null;\n=======\n    let a = { go() {} };\n>>>>>>> YENI\n"
    assert page_patch.apply(page, answer) == page.replace("    let a = null;", "    let a = { go() {} };")
    assert page_patch.apply(page, answer.replace("null", "1")) == ""
    assert page_patch.apply(page, "a\u00e7\u0131klama") == ""


def test_a_game_that_does_not_show_its_pieces_is_a_fault(tmp_path, monkeypatch):
    shot = tmp_path / "shot.png"
    shot.write_bytes(b"png")

    async def fake_ask(model, system, user, picture=None):
        return "YOK: taslar"

    monkeypatch.setattr(app_craft, "ask", fake_ask)
    monkeypatch.setattr(app_craft, "picture_of", lambda ws_dir: shot)
    assert "taslar" in asyncio.run(app_craft._seen(tmp_path, "satranc", "board", "sahte", []))[0]
    assert asyncio.run(app_craft._seen(tmp_path, "hesap", "calculator", "sahte", [])) == []


def test_pages_that_had_ready_made_versions_now_go_to_the_model(monkeypatch):
    monkeypatch.delenv("TEMPLATES", raising=False)
    for ask in ("su içme hatırlatıcısı uygulaması yap", "kahve dükkanım için tanıtım sitesi yap"):
        events = asyncio.run(project_flow._shipped(ask, "auto", None))
        assert events.ag_code.co_filename.endswith("app_craft.py"), ask


def test_a_button_that_does_nothing_is_reported(tmp_path):
    page = '<!doctype html><html><body><button>Bos</button><button onclick="this.textContent=1">Calisan</button></body></html>'
    found = _check(tmp_path, page, "app")
    assert any("Bos" in line and "Calisan" not in line for line in found)


def test_the_model_files_of_a_service_are_taken_by_name_only():
    fence = chr(96) * 3
    parts = [('handler.py', 'x = 1'), ('../evil.py', 'y'), ('server.py', 'z')]
    answer = ''.join(f'### {name}{chr(10)}{fence}python{chr(10)}{text}{chr(10)}{fence}{chr(10)}' for name, text in parts)
    assert service_craft.files_in(answer, ('server.py', 'handler.py')) == {'handler.py': 'x = 1' + chr(10), 'server.py': 'z' + chr(10)}


def test_the_model_judges_flow_logic():
    flow = {"steps": [{"id": "a", "label": "A", "type": "start"}, {"id": "b", "label": "B", "type": "end"}], "edges": [{"from": "a", "to": "b"}]}

    async def ask(system, user, model, tokens):
        assert "A ----> B" in user
        return {"hatalar": ["ters"]}

    assert asyncio.run(flowchart_studio.logic_faults("p", flow, ask, "m")) == ["ters"]
    assert "ters" in flowchart_studio.warning(flow)
