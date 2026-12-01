"""Counting computed by code, code-only answers, the household budget layout and figures checked against sources."""

import asyncio
import io
import json
import zipfile

import pytest

import code_only
import counting
import doc_store
import doc_stream
import document_factory
import figure_context
import portable_kit
import xlsx_flow

pytestmark = pytest.mark.integration


def test_counting_questions_are_computed():
    assert "540" in counting.answer("6 farklı kitap 3 öğrenciye, her öğrenci en az bir kitap alacak şekilde kaç farklı şekilde dağıtılır?")
    assert "120" in counting.answer("10 kişi arasından 3 kişilik bir ekip kaç farklı şekilde seçilir?")
    assert "120" in counting.answer("5 farklı kitap rafa kaç farklı şekilde dizilir?")
    assert counting.answer("5 kişi yan yana kaç farklı şekilde dizilir, Ali başta olacak?") == ""
    assert counting.answer("Bir elbise dolabı kaç liradır?") == ""


def _events(chunks):
    return [json.loads(c[6:]) for c in chunks if c.startswith("data: ")]


def _run(prompt, answer):
    async def source():
        for part in (answer[:10], answer[10:]):
            yield "data: " + json.dumps({"type": "token", "content": part}) + "\n\n"
        yield "data: " + json.dumps({"type": "done"}) + "\n\n"

    async def collect():
        return [c async for c in code_only.wrap(source(), prompt)]

    return _events(asyncio.run(collect()))


def test_code_only_leaves_the_block_and_drops_talk_and_demo():
    answer = "İşte kod:\n```python\ndef f():\n    return 1\n\n# Örnek kullanım\nprint(f())\n```\nBu fonksiyon 1 döndürür."
    events = _run("iki sayı toplayan fonksiyon, sadece kod", answer)
    assert [e["type"] for e in events] == ["token", "done"]
    assert events[0]["content"].startswith("```python\ndef f():")
    assert "print" not in events[0]["content"] and "İşte" not in events[0]["content"]
    assert len(_run("fonksiyon yaz", answer)) == 3


def test_household_budget_has_totals_and_no_invented_amounts():
    spec = xlsx_flow.household("Ev bütçesi tablosu yap: maaş, kira, market, fatura")
    rows = spec["sheets"][0]["rows"]
    assert [r[0] for r in rows] == ["Maaş", "Ek gelir", "Kira", "Market", "Fatura"]
    assert all(r[1] == 0 and r[2] == 0 for r in rows)
    assert [s["label"] for s in spec["sheets"][0]["summary"]] == ["Toplam Gelir", "Toplam Gider", "Kalan"]


def test_a_budget_table_is_a_spreadsheet_but_a_question_about_one_is_not():
    assert document_factory.detect_document_request("Aylık ev bütçesi tablosu hazırla: maaş, kira", False) == "xlsx"
    assert document_factory.detect_document_request("Bütçe tablosu nasıl hazırlanır?", False) is None


def test_household_budget_is_built_without_a_model(tmp_path):
    path = tmp_path / "doc_butce.xlsx"
    made = asyncio.run(xlsx_flow.generate("Aylık ev bütçesi tablosu hazırla", "tr", "yok", path))
    assert path.is_file() and made["quality_score"] == 100


def test_figures_the_sources_show_are_not_flagged(tmp_path, monkeypatch):
    monkeypatch.setattr(doc_store, "_folder", lambda: tmp_path)
    file_id = "doc-figtest1"
    doc_store.save(file_id, "blocks", {"title": "t", "blocks": [{"type": "paragraph", "text": "Oran %37, hedef %81."}]})
    doc_store.save_sources(file_id, "Rapora göre oran yüzde 37 oldu.")
    loose = " ".join(doc_stream.unbacked_figures("rapor yaz", file_id))
    assert "81" in loose and "37" not in loose


def test_a_downloaded_project_does_not_carry_its_keys(tmp_path):
    (tmp_path / ".data").mkdir()
    (tmp_path / ".data" / "keys.json").write_text("{}", encoding="utf-8")
    (tmp_path / "server.py").write_text("x = 1", encoding="utf-8")
    names = zipfile.ZipFile(io.BytesIO(portable_kit.archive(tmp_path, "p"))).namelist()
    assert "p/server.py" in names and not [n for n in names if ".data" in n]


def test_a_figure_used_for_something_else_than_in_the_source_is_named():
    spec = {"blocks": [{"text": "Elektrikli otomobil satışı 81 bin adede ulaştı."}, {"text": "Şarj istasyonu sayısı 37 bin oldu."}]}
    sources = "Elektrikli otomobil satışı ilk yarıda 81 bin adet olarak açıklandı. Ülkede 37 bin hastane yatağı bulunuyor."
    assert figure_context.doubtful(spec, sources) == ["37"]
