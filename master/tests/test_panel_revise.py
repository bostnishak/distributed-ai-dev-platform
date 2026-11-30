"""Changes asked for in everyday words reach the right screen, are checked, and never break a working one."""

import asyncio

import pytest

import panel_builder
import panel_check
import panel_revise

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("said", ["grafik koymamışsın", "sepet boş, düzelt", "bu böyle olacaktı yapmamışsın", "burayı beğenmedim daha sade olsun",
                                  "ürünlerde arama yok ki", "butona basınca bir şey olmuyor", "koyu tema olsun", "favoriler sayfası da ekle"])
def test_everyday_complaints_are_changes(said):
    assert panel_revise.is_complaint(said)


@pytest.mark.parametrize("said", ["merhaba", "grafik nedir", "bana yeni bir proje yap", "teşekkürler"])
def test_other_messages_are_left_alone(said):
    assert not panel_revise.is_complaint(said)


def test_colours_and_new_pages_are_understood_without_a_model():
    colors = ("#f8fafc", "#ffffff", "#4f46e5", "#06b6d4", "#111827")
    assert panel_revise.new_palette("koyu tema olsun", colors)[0] == "#0f172a"
    assert panel_revise.new_palette("renkleri yeşil yap", colors)[2] == "#16a34a"
    assert panel_revise.new_palette("grafik ekle", colors) is None
    assert panel_revise.new_page_name("bir de favoriler sayfası ekle", ["Sepet"]) == "Favoriler"
    assert panel_revise.new_page_name("sepet sayfası olsun", ["Sepet"]) == "" and panel_revise.new_page_name("grafik ekle", []) == ""


def _spec():
    return panel_builder.parse("Dükkan adlı uygulama.\nEkranlar: Ürünler, Sepet, Raporlar.\n\n1. Ürünler: tablo 2. Sepet: tablo 3. Raporlar: grafik")


def test_the_screen_named_in_the_message_is_chosen_else_the_models_choice():
    async def model(_instruction, _ask):
        return '{"screens": [2]}'

    assert asyncio.run(panel_revise.targets(_spec(), "sepette toplam yok", model)) == [1]
    assert asyncio.run(panel_revise.targets(_spec(), "grafikler çok küçük", model)) == [2]


def test_a_change_that_breaks_the_screen_is_not_applied(tmp_path, monkeypatch):
    (tmp_path / "js").mkdir()
    (tmp_path / "js" / "screen0.js").write_text("App.screen(0, () => {});\n", encoding="utf-8")
    results = iter([[], *[[panel_check.ERROR + "x is not defined"]] * 3])
    monkeypatch.setattr(panel_revise.panel_check, "screen", lambda *_a: next(results))
    monkeypatch.setattr(panel_revise.panel_check, "schema", lambda _ws: "")
    monkeypatch.setattr(panel_revise.panel_check, "look", lambda *_a: ({}, ""))

    async def generate(_ask):
        return "```js\nApp.screen(0, () => { x(); });\n```"

    ok, said = asyncio.run(panel_revise.change_screen(_spec(), tmp_path, 0, "grafik ekle", generate))
    assert not ok and "eski hâli duruyor" in said
    assert (tmp_path / "js" / "screen0.js").read_text(encoding="utf-8") == "App.screen(0, () => {});\n"


def test_a_sound_change_is_applied_and_says_what_was_checked(tmp_path, monkeypatch):
    (tmp_path / "js").mkdir()
    (tmp_path / "js" / "screen0.js").write_text("App.screen(0, () => {});\n", encoding="utf-8")
    monkeypatch.setattr(panel_revise.panel_check, "screen", lambda *_a: [])
    monkeypatch.setattr(panel_revise.panel_check, "schema", lambda _ws: "")
    monkeypatch.setattr(panel_revise.panel_check, "look", lambda ws, _i: ({}, (ws / "js" / "screen0.js").read_text(encoding="utf-8")))
    asked = []

    async def generate(ask):
        asked.append(ask)
        return "```js\nApp.screen(0, (root, ui) => { root.append(ui.chart('bar', ['a'], [])); });\n```"

    ok, said = asyncio.run(panel_revise.change_screen(_spec(), tmp_path, 0, "grafik koymamışsın", generate))
    assert ok and "doğrulandı: grafik" in said and "grafik koymamışsın" in asked[0]


def test_nothing_visibly_changed_is_not_called_applied_and_what_was_there_is_said(tmp_path, monkeypatch):
    """The failure the live conversation found: "applied" was reported although the screen looked the same."""
    (tmp_path / "js").mkdir()
    (tmp_path / "js" / "screen0.js").write_text("App.screen(0, () => {});\n", encoding="utf-8")
    monkeypatch.setattr(panel_revise.panel_check, "screen", lambda *_a: [])
    monkeypatch.setattr(panel_revise.panel_check, "schema", lambda _ws: "")
    monkeypatch.setattr(panel_revise.panel_check, "look", lambda *_a: ({"grafik": 2}, "aynı ekran"))

    async def generate(_ask):
        return "```js\nApp.screen(0, () => { /* baska kod, ayni gorunum */ const a = 1; });\n```"

    ok, said = asyncio.run(panel_revise.change_screen(_spec(), tmp_path, 0, "grafik koymamışsın", generate))
    assert not ok and "görünür bir değişiklik" in said and "zaten vardı (grafik (ui.chart): 2 adet)" in said


def test_the_visible_state_of_a_screen_is_read_in_a_real_browser(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    try:
        with sync_api.sync_playwright() as driver:
            driver.chromium.launch(channel="chrome").close()
    except sync_api.Error:
        pytest.skip("tarayıcı yok")
    (tmp_path / "index.html").write_text("<header><nav><button>A</button></nav></header><main><section><div class='calendar'>Takvim</div></section></main>", encoding="utf-8")
    counts, shown = panel_check.look(tmp_path, 0)
    assert counts["takvim"] == 1 and "Takvim" in shown


def test_a_page_described_by_what_it_does_is_a_new_page():
    have = ["Üye Listesi", "Gösterge Paneli"]
    assert panel_revise.new_page_name("ödemesi geciken üyeleri listeleyen bir sayfa ekle", have) == "Geciken Üyeler"
    assert panel_revise.new_page_name("yorumlar sayfası ekle", have) == "Yorumlar"
    assert panel_revise.new_page_name("bir sayfa ekle", have) == "" and panel_revise.new_page_name("bu sayfaya buton ekle", have) == ""


def test_the_words_that_describe_a_page_are_not_its_name():
    assert panel_revise.new_page_name("antrenör ekleme formu olan bir sayfa ekle", ["Üye Listesi"]) == "Antrenör Ekleme"


def test_the_object_suffix_is_not_part_of_a_page_name():
    assert panel_revise.new_page_name("antrenörlerin ders saatlerini gösteren bir sayfa ekle", ["Üye Listesi"]) == "Ders Saatleri"
