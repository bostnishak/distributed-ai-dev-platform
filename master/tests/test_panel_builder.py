"""Multi-screen apps: the specification is split into screens, the fixed shell works in a real browser, screens are repaired."""

import asyncio
import json
from pathlib import Path

import pytest

import panel_builder
import panel_check

pytestmark = pytest.mark.integration

_SET = json.loads((Path(__file__).resolve().parents[2] / "eval" / "datasets" / "panel_prompts.json").read_text(encoding="utf-8"))
_DATA = "App.data = {items: [{id: 1, ad: 'Birinci kayıt', tutar: 10}, {id: 2, ad: 'İkinci kayıt', tutar: 20}]};"
_GOOD = """App.screen(0, (root, ui) => {
  root.append(ui.card('Liste', ui.table({columns: [{key: 'ad', label: 'Ad'}], rows: ui.state.items}),
    ui.button('Ekle', () => { ui.state.items.push({id: 3, ad: 'Üçüncü kayıt'}); ui.save(); ui.refresh(); }),
    ui.chart('bar', ['a', 'b'], [{label: 'x', data: [1, 2]}])));
});"""
_DEAD = "App.screen(0, (root, ui) => { root.append(ui.card('Boş düğme ekranı, yeterince uzun bir açıklama metni', ui.button('Hiçbiri', () => {}))); });"


def _need_browser() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    try:
        with sync_api.sync_playwright() as driver:
            driver.chromium.launch(channel="chrome").close()
    except sync_api.Error as exc:
        pytest.skip(f"tarayıcı yok: {exc}")


def _prompt(spec: dict) -> str:
    return f"{spec['title']} adlı bir web uygulaması oluştur. {_SET['common']}\nRenk paleti: {', '.join(spec['colors'])}.\nEkranlar: {', '.join(spec['pages'])}.\n\n{spec['body']}"


@pytest.mark.parametrize("spec", _SET["projects"], ids=lambda s: s["key"])
def test_every_specification_is_split_into_its_screens(spec):
    parsed = panel_builder.parse(_prompt(spec))
    assert [name for name, _ in parsed.screens] == spec["pages"] and all(len(text) > 30 for _, text in parsed.screens), parsed.screens
    assert list(parsed.colors) == spec["colors"] and parsed.title == spec["title"]
    assert parsed.phone == (spec["key"] in ("banka", "yemek", "fitness"))


def test_a_short_request_is_left_to_the_ordinary_builder():
    assert panel_builder.parse("Basit bir yapılacaklar web uygulaması yap") is None


def _app(tmp_path, monkeypatch, screens: list[str]):
    spec = panel_builder.parse(_prompt(_SET["projects"][0]))
    monkeypatch.setattr(panel_builder.asset_vault, "localize", lambda _ws: None)
    for folder in ("css", "js"):
        (tmp_path / folder).mkdir()
    (tmp_path / "index.html").write_text(panel_builder.page(spec).replace('<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>\n', ""), encoding="utf-8")
    (tmp_path / "css" / "styles.css").write_text(panel_builder.styles(spec), encoding="utf-8")
    (tmp_path / "js" / "ui.js").write_text(panel_builder.load_prompt("panel_ui.js.txt"), encoding="utf-8")
    (tmp_path / "js" / "data.js").write_text(_DATA, encoding="utf-8")
    for index in range(len(spec.screens)):
        (tmp_path / "js" / f"screen{index}.js").write_text(screens[index] if index < len(screens) else "", encoding="utf-8")
    return spec


def test_the_shell_runs_and_the_check_names_dead_buttons(tmp_path, monkeypatch):
    _need_browser()
    _app(tmp_path, monkeypatch, [_GOOD])
    assert panel_check.screen(tmp_path, 0) == []
    (tmp_path / "js" / "screen0.js").write_text(_DEAD, encoding="utf-8")
    problems = panel_check.screen(tmp_path, 0)
    assert "Hiçbiri" in problems[0]


def test_a_failing_screen_is_written_again_with_the_browsers_complaint(tmp_path, monkeypatch):
    spec = _app(tmp_path, monkeypatch, [])
    answers = iter(["```js\n// grafik buraya gelecek\n```", f"```js\n{_GOOD}\n```"])
    asked = []
    monkeypatch.setattr(panel_builder.panel_check, "screen", lambda *_a: [])

    async def generate(ask: str) -> str:
        asked.append(ask)
        return next(answers)

    assert asyncio.run(panel_builder._write_screen(spec, tmp_path, 0, generate)) == []
    assert "yer tutucu" in asked[1] and (tmp_path / "js" / "screen0.js").read_text(encoding="utf-8").startswith("App.screen(0")


def test_the_events_are_the_ones_the_chat_stream_can_show(tmp_path, monkeypatch):
    """The failure the live run found: the plan event lacked a field the chat formatter reads."""
    import assistant_stream_fastpaths as fp
    import config

    monkeypatch.setattr(config, "WORKSPACES_DIR", tmp_path / "ws")
    monkeypatch.setattr(panel_builder.asset_vault, "localize", lambda _ws: None)
    monkeypatch.setattr(panel_builder.panel_check, "screen", lambda *_a: [])
    monkeypatch.setattr(panel_builder.panel_check, "data", lambda _ws: [])

    async def unchanged(_ws, done):
        return done

    async def written(*_a, **_k):
        return _GOOD

    monkeypatch.setattr(panel_builder.done_gate, "apply", unchanged)
    import workspace_builder as wb

    monkeypatch.setattr(wb, "_ollama_generate", written)

    async def run():
        return [event async for event in panel_builder.stream_generate(_prompt(_SET["projects"][0]), "m")]

    events = asyncio.run(run())
    shown = [fp._format_project_evt(event) for event in events]
    assert events[-1]["type"] == "done" and any(shown)


def test_a_screen_with_its_own_timer_does_not_freeze_and_a_busy_loop_is_reported(tmp_path, monkeypatch):
    """The failure the live run found: setInterval plus refresh multiplied timers until the page stopped answering."""
    _need_browser()
    ticking = ("App.screen(0, (root, ui) => { root.append(ui.card('Saatli ekran, yeterince uzun bir açıklama metni burada', ui.button('Yenile', () => ui.refresh())));"
               " setInterval(() => ui.refresh(), 100); ui.refresh(); });")
    _app(tmp_path, monkeypatch, [ticking])
    assert not any("dondu" in p for p in panel_check.screen(tmp_path, 0))
    (tmp_path / "js" / "screen0.js").write_text("App.screen(0, () => { for (;;) {} });", encoding="utf-8")
    monkeypatch.setattr(panel_check, "_LIMIT_S", 12)
    assert panel_check.screen(tmp_path, 0) == [panel_check._FROZEN]


def test_what_the_specification_asks_for_is_counted_on_the_screen(tmp_path, monkeypatch):
    wanted = panel_builder.expected("15 hisselik tablo, arama, izleme düğmesi ve çizgi grafik")
    assert wanted == {"satir": 15, "grafik": 1, "arama": 1, "dugme": 1}
    assert panel_builder.expected("8x12 koltuk haritası") == {"koltuk": 96}
    assert "ui.seats" in panel_builder.widget_hints("8x12 koltuk haritası") and panel_builder.widget_hints("Gelir grafiği") == ""
    _need_browser()
    _app(tmp_path, monkeypatch, [_GOOD])
    problems = panel_check.screen(tmp_path, 0, wanted)
    assert ("tablo satırı: en az 15 olmalı, 2 var" in problems[0] and "arama" not in problems[0])


def test_sample_data_with_two_records_is_not_enough():
    assert panel_check.short_lists({"hisseler": 12}) == []
    assert "hisseler (2 kayıt)" in panel_check.short_lists({"hisseler": 2})[0] and panel_check.short_lists({})


def test_a_button_that_only_holds_a_comment_is_a_stub():
    assert panel_builder._STUB_RE.search("ui.button('Öde', () => { /* Ödeme işlemi */ })")
    assert panel_builder._STUB_RE.search("onClick: () => {}") and not panel_builder._STUB_RE.search("() => { db.a = 1; }")
    assert panel_check.short_lists({"hesaplar": 3, "hareketler": 12}) == []


def test_the_new_widgets_draw_and_the_model_is_given_the_real_field_names(tmp_path, monkeypatch):
    _need_browser()
    widgets = ("App.screen(0, (root, ui) => { root.append(ui.grid(2, ui.tile({title: 'Albüm', art: true, actions: [{label: 'Çal', onClick: () => ui.toast('çalıyor')}]}),"
               " ui.tile({title: 'Diğer albüm', text: 'sanatçı adı burada'})), ui.seats(2, 3, {taken: ['A1'], selected: null, onPick: id => ui.toast(id)}), ui.seats(1, 2, {selected: 'A2'}), ui.calendar({year: 2026, month: 11, events: [{date: '2026-11-05', title: 'Teslim'}]}), ui.calendar({year: 2026, month: 11, events: [{date: '2026-11-05', title: 'Teslim'}]}), ui.steps(['Hazır', 'Yolda'], 1),"
               " ui.board([{title: 'Yapılacak', cards: [{title: 'Kart'}]}, {title: 'Bitti', cards: []}], () => ui.toast('taşındı')), () => ui.h('p', null, 'işlevden gelen')); });")
    _app(tmp_path, monkeypatch, [widgets])
    assert panel_check.screen(tmp_path, 0) == []
    schema = panel_check.schema(tmp_path)
    assert "db.items: 2 kayıt; alanlar: id, ad, tutar" in schema


def test_a_screen_that_stays_broken_is_replaced_by_a_working_table(tmp_path, monkeypatch):
    spec = _app(tmp_path, monkeypatch, [])
    monkeypatch.setattr(panel_builder.panel_check, "screen", lambda *_a: [panel_check.ERROR + "missing ) after argument list"])
    monkeypatch.setattr(panel_builder.panel_check, "schema", lambda _ws: "")

    async def broken(_ask: str) -> str:
        return "```js\nApp.screen(0, ( => {\n```"

    left = asyncio.run(panel_builder._write_screen(spec, tmp_path, 0, broken))
    assert "yalnız veri tablosu" in left[0]
    assert "ui.table" in (tmp_path / "js" / "screen0.js").read_text(encoding="utf-8")
    monkeypatch.undo()


def test_a_runtime_error_is_reported_with_the_line_that_caused_it(tmp_path, monkeypatch):
    _need_browser()
    _app(tmp_path, monkeypatch, ["App.screen(0, (root, ui) => {\n  const x = ui.state.yok.adi;\n});"])
    problems = panel_check.screen(tmp_path, 0)
    assert "ui.state.yok.adi" in panel_builder._error_line(tmp_path / "js" / "screen0.js", problems)


def test_code_is_written_without_repetition_penalties():
    """The failure the live run found: penalties made the model drop closing brackets."""
    from gateway.client_helpers import DECODING_PROFILES

    assert DECODING_PROFILES["code"]["repeat_penalty"] == 1.0 and DECODING_PROFILES["code"]["presence_penalty"] == 0.0


@pytest.mark.parametrize("broken", [
    "App.screen(0, (root, ui) => {\n  const a = ui.grid(2, [1, 2].map(k => ui.tile({ title: '(' }))]);\n  root.append(a);\n});\n",  # ] without [
    "App.screen(0, (root, ui) => {\n  const a = ui.card('x', ui.row(ui.badge(`${1})`));\n  root.append(a);\n});\n",  # one ) short
    "App.screen(0, (root, ui) => {\n  root.append(ui.badge('a')));\n});\n",  # one ) too many
])
def test_unbalanced_brackets_are_mended(broken):
    import panel_mend

    if panel_mend.parses("1;") is None:
        pytest.skip("node yok")
    assert not panel_mend.parses(broken)
    assert panel_mend.parses(panel_mend.mend(broken))


def test_valid_and_hopeless_code_is_left_as_it_is():
    import panel_mend

    assert panel_mend.mend("const a = (1);\n") == "const a = (1);\n"
    assert panel_mend.mend("const = ;\n") == "const = ;\n"


def test_an_empty_board_is_reported(tmp_path, monkeypatch):
    _need_browser()
    empty = ("App.screen(0, (root, ui) => { root.append(ui.card('Boş pano ve boş grafik, yeterince uzun bir açıklama'), ui.board([{title: 'A', cards: []}], () => {}),"
             " ui.chart('doughnut', ['a', 'b'], [{label: 'x', data: [0, 0]}])); });")
    _app(tmp_path, monkeypatch, [empty])
    problems = " ".join(panel_check.screen(tmp_path, 0))
    assert "panoda hiç kart yok" in problems  # the test page has no chart library, so the empty chart is checked in live runs


def test_html_text_and_dead_columns_are_reported_and_chart_kinds_counted(tmp_path, monkeypatch):
    assert panel_builder.expected("satış çizgi grafiği, kategori halka grafiği ve sütun grafiği")["grafik"] == 3
    _need_browser()
    bad = ("App.screen(0, (root, ui) => { root.append(ui.card('Sipariş listesi, yeterince uzun bir açıklama', ui.table({columns: [{key: 'ad', label: 'Ad'}, {key: 'yok', label: 'Adres'},"
           " {key: 'ad', label: 'Seç', format: () => '<input type=checkbox>'}], rows: [{ad: 'a'}, {ad: 'b'}, {ad: 'c'}]}))); });")
    _app(tmp_path, monkeypatch, [bad])
    problems = " ".join(panel_check.screen(tmp_path, 0))
    assert "HTML kodu" in problems and '"Adres" sütunu' in problems


def test_a_value_given_as_a_tag_name_is_shown_as_text(tmp_path, monkeypatch):
    _need_browser()
    _app(tmp_path, monkeypatch, ["App.screen(0, (root, ui) => { root.append(ui.card('Değer etiket adı yerine verilmiş, yeterince uzun bir açıklama', ui.h(1.2, {class: 'up'}))); });"])
    assert panel_check.screen(tmp_path, 0) == []


def test_history_arrays_are_asked_for_when_a_chart_is_wanted():
    assert "gecmis" in panel_builder._data_ask(panel_builder.parse(_prompt(_SET["projects"][0])))


def test_actions_written_in_other_spellings_still_work(tmp_path, monkeypatch):
    _need_browser()
    screen = ("App.screen(0, (root, ui) => { root.append(ui.card('Farklı yazılmış düğmeler, yeterince uzun bir açıklama metni', ui.grid(2,"
              " ui.tile({title: 'a', actions: [{text: 'Ekle', onclick: () => ui.toast('eklendi')}]}), ui.tile({title: 'b', actions: [{label: 'Bak'}]})),"
              " ui.table({columns: [{key: 'ad', label: 'Ad'}], rows: ui.state.items, actions: [{name: 'Sil', action: () => ui.toast('silindi')}]}))); });")
    _app(tmp_path, monkeypatch, [screen])
    assert panel_check.screen(tmp_path, 0) == []


def test_the_gallery_brings_its_own_search_and_records_can_be_charted(tmp_path, monkeypatch):
    _need_browser()
    screen = ("App.screen(0, (root, ui) => { root.append(ui.card('Galeri, yeterince uzun bir açıklama metni burada', ui.gallery(ui.state.items, x => ui.tile({title: x.ad}), 2)),"
              " ui.chart('doughnut', ['x'], ui.state.items)); });")
    _app(tmp_path, monkeypatch, [screen])
    assert panel_check.screen(tmp_path, 0, {"arama": 1, "kart": 3}) == []


def test_a_main_table_that_opens_empty_counts_as_broken(tmp_path, monkeypatch):
    _need_browser()
    _app(tmp_path, monkeypatch, ["App.screen(0, (root, ui) => { root.append(ui.card('Boş açılan ana tablo, yeterince uzun bir açıklama metni', ui.table({columns: [{key: 'ad', label: 'Ad'}], rows: []}))); });"])
    problems = panel_check.screen(tmp_path, 0, {"satir": 5})
    assert "tablo boş açılıyor" in problems[0] and panel_builder._is_broken(problems[0])


def test_a_semicolon_in_an_object_and_a_misspelled_name_are_repaired():
    import panel_mend

    broken = "const x = ui.h('span', { style: 'color: ' + renk; class: sinif }, 1);\n"
    if panel_mend.parses("1;") is not None:
        assert panel_mend.parses(panel_mend.mend(broken))
    code = "const hisse = bul(p.id);\nif (hisce) { toplam += hisce.fiyat; }\n"
    assert panel_mend.misspelled(code, "hata: hisce is not defined") == "const hisse = bul(p.id);\nif (hisse) { toplam += hisse.fiyat; }\n"
    assert panel_mend.misspelled(code, "hata: zzzz is not defined") is None and panel_mend.misspelled(code, "temiz") is None


def test_the_data_request_names_every_screen_and_today():
    from datetime import UTC, datetime

    spec = panel_builder.parse(_prompt(_SET["projects"][0]))
    ask = panel_builder._data_ask(spec)
    assert datetime.now(UTC).date().isoformat() in ask and all(f"'{name}'" in ask for name, _ in spec.screens)


def test_emojis_are_removed_unless_the_user_asks_for_them(tmp_path):
    import emoji_policy

    party, paw = chr(0x1F389), chr(0x1F415)
    assert emoji_policy.clean(f"Kaydedildi {party}{chr(0x2705)} {chr(0x2192)} {chr(0x2605)}") == f"Kaydedildi {chr(0x2713)} {chr(0x2192)} {chr(0x2605)}"
    assert emoji_policy.wanted("her kartta emoji istiyorum") and not emoji_policy.wanted("emoji kullanma") and not emoji_policy.wanted("sade bir site")
    (tmp_path / "a.js").write_text(f"const x = '{paw} Bono';", encoding="utf-8")
    assert emoji_policy.clean_workspace(tmp_path) == 1 and (tmp_path / "a.js").read_text(encoding="utf-8") == "const x = ' Bono';"
    plain = panel_builder.parse(_prompt(_SET["projects"][0]))
    assert "Emoji KULLANMA" in panel_builder._data_ask(plain)
    asked = panel_builder.parse(_prompt(_SET["projects"][0]) + " Emoji istiyorum.")
    assert "emoji alanı" in panel_builder._data_ask(asked) and party in panel_builder._finished(party, asked)


def test_line_icons_are_drawn_for_named_pictures(tmp_path, monkeypatch):
    _need_browser()
    _app(tmp_path, monkeypatch, ["App.screen(0, (root, ui) => { root.append(ui.card('Çizgi simgeli kart, yeterince uzun bir açıklama metni burada', ui.tile({title: 'Ev', art: 'ev'}), ui.icon('sepet'))); });"])
    assert panel_check.screen(tmp_path, 0) == []


def test_a_repeated_state_declaration_is_dropped_and_screen_names_pick_widgets():
    import panel_mend

    twice = "App.screen(0, (root, ui) => {\n  const db = ui.state;\n  const db = ui.state; // again\n  root.append(ui.badge(db.a));\n});\n"
    if panel_mend.parses("1;") is not None:
        assert panel_mend.parses(panel_mend.mend(twice))
    spec = panel_builder.parse("Pano uygulaması.\nEkranlar: Pano, Takvim, Ekip.")
    assert "ui.board" in panel_builder._screen_ask(spec, 0, "") and "ui.calendar" in panel_builder._screen_ask(spec, 1, "")


def test_an_empty_gallery_is_reported(tmp_path, monkeypatch):
    _need_browser()
    _app(tmp_path, monkeypatch, ["App.screen(0, (root, ui) => { root.append(ui.card('Boş galeri, yeterince uzun bir açıklama metni burada', ui.gallery(ui.state.yok, x => ui.tile({title: x.ad})))); });"])
    assert any("ızgarası boş" in p for p in panel_check.screen(tmp_path, 0))


def test_a_screens_own_menu_does_not_join_the_apps_menu(tmp_path, monkeypatch):
    _need_browser()
    own = ("App.screen(0, (root, ui) => { root.append(ui.card('Kendi menüsü olan ekran, yeterince uzun bir açıklama metni',"
           " ui.h('nav', null, ui.button('Elektronik', () => ui.toast('x'))))); });")
    _app(tmp_path, monkeypatch, [own])
    assert panel_check.screen(tmp_path, 0) == []
    from playwright.sync_api import sync_playwright

    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.goto((tmp_path / "index.html").as_uri())
        assert page.locator("nav button").count() == len(panel_builder.parse(_prompt(_SET["projects"][0])).screens)
        browser.close()


def test_screen_code_returned_as_data_is_sent_back(tmp_path, monkeypatch):
    spec = _app(tmp_path, monkeypatch, [])
    monkeypatch.setattr(panel_builder.panel_check, "data", lambda _ws: [])
    answers, asked = iter(["```js\nApp.screen(0, (root, ui) => {});\n```", "```js\n" + _DATA + "\n```"]), []

    async def generate(ask: str) -> str:
        asked.append(ask)
        return next(answers)

    assert asyncio.run(panel_builder._write_data(tmp_path, spec, generate)).startswith("App.data")
    assert "veri yerine ekran kodu" in asked[1]
