"""A detailed app specification must be built, whatever words (grafik, tablo, formül) it contains."""

import asyncio
import json
from pathlib import Path

import pytest

import assistant_cad_cnc as cad
import assistant_stream_fastpaths as fp
import panel_builder
import panel_plan

pytestmark = pytest.mark.unit

_SET = json.loads((Path(__file__).resolve().parents[2] / "eval" / "datasets" / "panel_prompts.json").read_text(encoding="utf-8"))


def _prompt(spec: dict) -> str:
    parts = [f"{spec['title']} adlı bir web uygulaması oluştur.", "", _SET["common"], f"Ekranlar: {', '.join(spec['pages'])}.", spec["body"]]
    return chr(10).join(parts)


@pytest.mark.parametrize("spec", _SET["projects"], ids=lambda s: s["key"])
def test_every_panel_spec_reaches_the_project_builder(spec, monkeypatch):
    """The failure the live exam found: the platform drew an SVG chart out of the words of the specification."""
    sentinel = object()
    monkeypatch.setattr(fp, "_try_project_build_fastpath", lambda *_a: sentinel)
    assert cad.is_app_spec(_prompt(spec))
    assert asyncio.run(fp.dispatch_chat_fastpath(_prompt(spec), None, "", False)) is sentinel


def test_plain_chart_and_question_requests_are_not_app_specs():
    assert not cad.is_app_spec("Ocak 5, Şubat 8 verileriyle çubuk grafik çiz")
    assert not cad.is_app_spec("index.html dosyası nedir?")


def test_a_library_name_is_not_a_file_to_write():
    import workspace_builder as wb

    files, _dirs = wb._extract_requested_paths("index.html ve js/app.js olsun. Grafikler için Chart.js ve Node.js kullan.")
    assert files == ["index.html", "js/app.js"]


def test_a_field_called_aciklama_is_not_a_question():
    assert cad.is_project_build_request("Gider takip web uygulaması yap: tutar ve açıklama alanı olsun", None)
    assert not cad.is_project_build_request("Web uygulaması yapma sürecini açıkla", None)


_WISHES = ("bana eticaret ile ilgili örnek bir web sitesi hazırla", "sadece e ticaret sitesi istiyorum", "spor salonu için sistem istiyorum",
           "kuaför randevu sitesi", "bir restoran uygulaması yap", "E-ticaret sitesi istiyorum, bana örnek bir şey hazırla")
_NOT_WISHES = ("e ticaret sitesi nasıl yapılır", "Basit bir yapılacaklar web uygulaması yap", "hesap makinesi uygulaması yap", "web sitem yavaş, düzelt",
               "güneş sistemi hakkında ödev hazırla", "python ile stok takip sistemi yap", "tek sayfa bir tanıtım sitesi yap", "merhaba nasılsın")


@pytest.mark.parametrize("wish", _WISHES)
def test_a_one_line_wish_for_a_site_is_built_with_planned_pages(wish):
    assert panel_plan.wants_pages(wish) and cad.is_project_build_request(wish, None)


@pytest.mark.parametrize("other", _NOT_WISHES)
def test_other_messages_do_not_get_planned_pages(other):
    assert not panel_plan.wants_pages(other)


def test_the_plan_becomes_a_specification_the_builder_can_read():
    async def answer(_system, _user):
        return ('{"title": "Kitap Dünyası", "colors": ["#111111", "#222222", "#d97706", "#84cc16", "#fafaf9"], "screens": ['
                '{"name": "Ana Sayfa", "content": "8 kartlık kart ızgarası: arama, sepete ekle düğmesi"},'
                '{"name": "Sepet", "content": "tablo ve ödeme formu"}, {"name": "Raporlar", "content": "sütun grafik"}]}')

    spec = panel_builder.parse(asyncio.run(panel_plan.expand("kitap sitesi istiyorum", {"features": ["sepet"]}, answer)))
    assert spec.title == "Kitap Dünyası" and [name for name, _ in spec.screens] == ["Ana Sayfa", "Sepet", "Raporlar"]
    assert "arama" in spec.screens[0][1] and spec.colors[2] == "#d97706" and "kitap sitesi istiyorum" in spec.request

    async def nothing(_system, _user):
        return "anlamadım"

    assert len(panel_builder.parse(asyncio.run(panel_plan.expand("kitap sitesi istiyorum", {}, nothing))).screens) == 3
