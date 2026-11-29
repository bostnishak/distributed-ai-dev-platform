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
    bg, card, main, accent, text = spec["colors"]
    return _SET["template"].format(title=spec["title"], summary=spec["summary"], p2=spec["p2"], p3=spec["p3"], bg=bg, card=card, main=main, accent=accent, text=text)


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
