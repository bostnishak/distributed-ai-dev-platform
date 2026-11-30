"""A form is filled in and sent: one that raises or saves nothing is not "working"."""

import pytest

import panel_check
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration

_PAGE = """<!doctype html><meta charset="utf-8"><body><header><nav><button type="button">Antrenör</button></nav></header><main><section hidden></section></main>
<script src="js/ui.js"></script><script>App.data = { antrenorler: [{ id: 1, ad: 'Ali' }] };</script><script src="js/screen0.js"></script></body>"""
_GOOD = "App.screen(0, (root, ui) => { root.append(ui.form([{name:'ad', label:'Ad'}], 'Kaydet', v => { ui.state.antrenorler.push(v); }), ui.table({columns:[{key:'ad', label:'Ad'}], rows: ui.state.antrenorler})); });"
_EXTRA_ARGUMENT = "App.screen(0, (root, ui) => { root.append(ui.form([{name:'ad', label:'Ad'}], 'Kaydet', {ad:''}, v => { ui.state.antrenorler.push(v); }), ui.table({columns:[{key:'ad', label:'Ad'}], rows: ui.state.antrenorler})); });"
_SILENT = "App.screen(0, (root, ui) => { root.append(ui.form([{name:'ad', label:'Ad'}], 'Kaydet', () => 'Eksik alan'), ui.h('p', null, 'Antrenör listesi burada durur, sayfa boş değildir.')); });"
_RAISES = "App.screen(0, (root, ui) => { root.append(ui.form([{name:'ad', label:'Ad'}], 'Kaydet', v => { ui.state.yok.push(v); }), ui.h('p', null, 'Antrenör listesi burada durur, sayfa boş değildir.')); });"


def _app(tmp_path, screen):
    (tmp_path / "js").mkdir()
    (tmp_path / "index.html").write_text(_PAGE, encoding="utf-8")
    (tmp_path / "js" / "ui.js").write_text(load_prompt("panel_ui.js.txt"), encoding="utf-8")
    (tmp_path / "js" / "screen0.js").write_text(screen, encoding="utf-8")
    return panel_check.screen(tmp_path, 0, {})


@pytest.mark.parametrize(("screen", "said"), [(_GOOD, ""), (_EXTRA_ARGUMENT, ""), (_SILENT, "form kaydetmiyor"), (_RAISES, "form gönderilince hata")])
def test_forms_are_really_used(tmp_path, screen, said):
    pytest.importorskip("playwright.sync_api")
    problems = " | ".join(_app(tmp_path, screen))
    assert (said in problems) if said else "form" not in problems
