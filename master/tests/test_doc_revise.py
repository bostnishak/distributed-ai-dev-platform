"""A change to a delivered document touches only what was named; the rest stays word for word."""

import asyncio
import copy
import io
import json

import pytest

import doc_append
import doc_parts
import doc_revise
import doc_store

pytestmark = pytest.mark.integration

_BLOCKS = {"kind": "blocks", "spec": {"title": "Pazar Raporu", "subtitle": "", "sources": [], "blocks": [
    {"type": "heading", "text": "Giriş", "level": 1}, {"type": "para", "text": "Uzun bir giriş paragrafı."},
    {"type": "heading", "text": "Pazar", "level": 1}, {"type": "para", "text": "Pazar metni."}, {"type": "table", "headers": ["a"], "rows": [["1"]]},
    {"type": "heading", "text": "Sonuç", "level": 1}, {"type": "para", "text": "Sonuç metni."}]}}
_SLIDES = {"kind": "sections", "spec": {"title": "Sunum", "summary": "", "sections": [{"heading": f"Konu {i}", "content": f"Metin {i}."} for i in range(1, 6)]}}


def _history(file_id="doc-20260101-000000-aaaaaa", ext="docx"):
    return json.dumps([{"role": "user", "text": "rapor hazırla"}, {"role": "assistant", "text": f"[indir](/api/assistant/media/{file_id}.{ext})"}])


@pytest.mark.parametrize("said", ["giriş bölümünü kısalt", "sonuna kaynakça ekle", "bunu word olarak da ver", "3. slaytı sil ve renkleri koyu yap", "tarihleri 10-14 Mart yap, başka bir şeye dokunma", "ulaşım satırı da ekle"])
def test_a_follow_up_goes_to_the_document(monkeypatch, said):
    monkeypatch.setattr(doc_store, "load", lambda _id: copy.deepcopy(_BLOCKS))
    assert doc_revise.target(said, _history())


@pytest.mark.parametrize("said", ["teşekkürler", "yeni bir rapor hazırla", "iklim hakkında sunum hazırla", "projeye arama ekle", "bu ne demek?"])
def test_other_messages_are_not_document_changes(monkeypatch, said):
    monkeypatch.setattr(doc_store, "load", lambda _id: copy.deepcopy(_BLOCKS))
    assert doc_revise.target(said, _history()) is None
    assert doc_revise.target("giriş bölümünü kısalt", "[]") is None


def test_only_the_named_part_is_rewritten(monkeypatch):
    async def model(_instruction, _current):
        return "Kısa giriş."

    monkeypatch.setattr(doc_revise, "_ask", model)
    _, changed, done = asyncio.run(doc_revise.change("giriş bölümünü kısalt", "docx", copy.deepcopy(_BLOCKS)))
    assert done and changed["spec"]["blocks"][1] == {"type": "para", "text": "Kısa giriş."} and changed["spec"]["blocks"][2:] == _BLOCKS["spec"]["blocks"][2:]


def test_a_slide_is_deleted_and_the_deck_stays_the_same_deck():
    _, changed, done = asyncio.run(doc_revise.change("3. slaytı sil ve renkleri koyu yap", "pptx", copy.deepcopy(_SLIDES)))
    assert [s["heading"] for s in changed["spec"]["sections"]] == ["Konu 1", "Konu 3", "Konu 4", "Konu 5"] and changed["spec"]["theme"] == "dark" and len(done) == 2


def test_a_bibliography_is_never_invented_and_a_format_change_keeps_the_text():
    fmt, changed, done = asyncio.run(doc_revise.change("sonuna kaynakça ekle", "docx", copy.deepcopy(_BLOCKS)))
    assert changed["spec"]["blocks"][-1]["text"].startswith("[Kaynakları buraya ekleyin") and "uydurmadım" in done[0]
    fmt, same, done = asyncio.run(doc_revise.change("bunu pdf olarak da ver", "docx", copy.deepcopy(_BLOCKS)))
    assert fmt == "pdf" and same["spec"]["blocks"] == _BLOCKS["spec"]["blocks"]


def test_what_cannot_be_placed_changes_nothing():
    _, _, done = asyncio.run(doc_revise.change("daha güzel olsun", "docx", copy.deepcopy(_BLOCKS)))
    assert done == [] and "1. Giriş" in doc_revise._unplaced(_BLOCKS)


def test_rendering_both_formats(tmp_path):
    for fmt in ("docx", "pdf"):
        doc_revise.render(copy.deepcopy(_BLOCKS), fmt, tmp_path / f"a.{fmt}")
        assert (tmp_path / f"a.{fmt}").stat().st_size > 1000


def test_adding_to_an_uploaded_word_file_keeps_every_paragraph():
    from docx import Document

    document = Document()
    document.add_heading("Başlık", 1)
    document.add_paragraph("Var olan metin.")
    raw = io.BytesIO()
    document.save(raw)
    data, before = doc_append.appended(raw.getvalue(), "Sonraki Adımlar", "Birinci adım.\n\n- ikinci")
    texts = [p.text for p in Document(io.BytesIO(data)).paragraphs]
    assert texts[:before] == ["Başlık", "Var olan metin."] and texts[before:] == ["Sonraki Adımlar", "Birinci adım.", "ikinci"]
    assert doc_append.wanted("bu rapora 'Sonraki Adımlar' bölümü ekle", "a.docx") and not doc_append.wanted("özetle", "a.docx")


def test_the_requested_slide_count():
    assert doc_parts.slides_asked("6 slaytlık sunum", "pptx") == 6
    spec = {"sections": [{"heading": "A", "content": "Bir. İki. Üç. Dört."}, {"heading": "B", "content": "Bir."}], "table_rows": [["x"]]}
    fitted = doc_parts.fit_slides(spec, 6)
    assert len(fitted["sections"]) == 5 and fitted["table_rows"] == []


def test_a_deck_from_the_slide_studio_is_changed_not_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(doc_store, "_folder", lambda: tmp_path)
    doc_store.save_deck({"filename": "pres-20260101-000000-abcdef.pptx", "title": "Eğitim", "subtitle": "", "slides": [{"title": f"Slayt {i}", "bullets": ["a", "b"]} for i in range(2, 7)]})
    history = _history("pres-20260101-000000-abcdef", "pptx")
    found = doc_revise.target("3. slaytı sil ve renkleri koyu yap", history)
    assert found
    fmt, changed, _done = asyncio.run(doc_revise.change("3. slaytı sil ve renkleri koyu yap", "pptx", found[2]))
    assert [s["heading"] for s in changed["spec"]["sections"]] == ["Slayt 2", "Slayt 4", "Slayt 5", "Slayt 6"] and changed["spec"]["title"] == "Eğitim"
    doc_revise.render(changed, fmt, tmp_path / "a.pptx")
    from pptx import Presentation

    assert len(Presentation(str(tmp_path / "a.pptx")).slides) == 5


def test_a_row_is_added_however_the_request_is_phrased():
    book = {"kind": "workbook", "spec": {"title": "Bütçe", "sheets": [{"headers": ["Kalem", "Tutar"], "rows": [["Kira", 100]]}]}}
    _, changed, done = asyncio.run(doc_revise.change("ulaşım satırı da ekle", "xlsx", book))
    assert changed["spec"]["sheets"][0]["rows"][-1] == ["Ulaşım", 0] and done


def test_a_budget_without_figures_is_left_blank():
    import xlsx_flow

    assert xlsx_flow._own_figures_missing("aylık ev bütçesi tablosu yap excel olarak: gelir, kira, fatura")
    assert not xlsx_flow._own_figures_missing("bütçe tablosu: kira 4500, market 3000") and not xlsx_flow._own_figures_missing("örnek bütçe tablosu yap")
