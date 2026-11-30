"""A screen never shows "undefined" or an empty column only because a field name was written differently."""

import pytest

import panel_check
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration

_SCREEN = """App.screen(0, (root, ui) => {
  const rows = [{ urunAdi: 'Kalem', stok_adedi: 3 }, { urunAdi: 'Silgi', stok_adedi: 5 }, { urunAdi: 'Defter', stok_adedi: 7 }];
  root.append(ui.table({ columns: [{ key: 'urun_adi', label: 'Ürün adı' }, { key: 'stok', label: 'Stok Adedi' }, { key: 'fiyat', label: 'Fiyat' }], rows }));
  root.append(ui.h('p', { id: 'metin' }, `Toplam: ${rows[0].toplam} / ${rows[0].fiyat * 2}`));
});"""


def test_renamed_fields_are_found_and_gaps_are_dashes(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    (tmp_path / "ui.js").write_text(load_prompt("panel_ui.js.txt"), encoding="utf-8")
    (tmp_path / "s.js").write_text(_SCREEN, encoding="utf-8")
    (tmp_path / "index.html").write_text('<!doctype html><meta charset="utf-8"><title>d</title><header><nav><button>a</button></nav><button id="reset">x</button></header>'
                                         '<main><section hidden></section></main><script src="ui.js"></script><script src="s.js"></script>', encoding="utf-8")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("tarayıcı yok")
        page = browser.new_page()
        page.goto((tmp_path / "index.html").as_uri())
        first = page.locator("tbody tr").first.inner_text()
        paragraph = page.locator("#metin").inner_text()
        found = page.evaluate(panel_check._LOOK)
        browser.close()
    assert "Kalem" in first and "3" in first and "undefined" not in first
    assert paragraph == "Toplam: — / —"
    assert any("undefined/NaN" in problem for problem in found)
