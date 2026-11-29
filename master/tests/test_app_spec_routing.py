"""A detailed app specification must be built, whatever words (grafik, tablo, formül) it contains."""

import asyncio
import json
from pathlib import Path

import pytest

import assistant_cad_cnc as cad
import assistant_stream_fastpaths as fp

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
