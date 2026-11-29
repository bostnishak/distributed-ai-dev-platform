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
    asked = []

    async def generate(ask):
        asked.append(ask)
        return "```js\nApp.screen(0, (root, ui) => { root.append(ui.chart('bar', ['a'], [])); });\n```"

    ok, said = asyncio.run(panel_revise.change_screen(_spec(), tmp_path, 0, "grafik koymamışsın", generate))
    assert ok and "doğrulandı: grafik" in said and "grafik koymamışsın" in asked[0]
