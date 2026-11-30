"""Empty, broken or absurd input is answered in words; nothing is a server error and no model is kept busy."""

import asyncio
import io
import zipfile

import pytest
from fastapi import UploadFile

import assistant_cad_cnc as cad
import chat_intent
import followup
import reasoning_mode
import reply_labels
import table_stats
import upload_answers
import zip_facts

pytestmark = pytest.mark.integration


def _zip(**files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name.replace("__", "."), data)
    return buffer.getvalue()


def _answer(name, data, prompt="incele"):
    return asyncio.run(upload_answers.refusal(UploadFile(io.BytesIO(data), filename=name), prompt))


def test_unusable_uploads_are_named_for_what_they_are():
    empty = io.BytesIO()
    zipfile.ZipFile(empty, "w").close()
    assert "boş" in _answer("a.zip", empty.getvalue()) and "bozuk" in _answer("a.zip", b"PK nope")
    assert "yalnız başlık" in _answer("a.csv", b"ad,tutar\n") and "boş" in _answer("a.csv", b",\n\n")
    assert "okunamadı" in _answer("a.pdf", b"\x00\x01 not a pdf") and "resim değil" in _answer("a.png", b"hello")
    escaping = io.BytesIO()
    with zipfile.ZipFile(escaping, "w") as archive:
        archive.writestr("../disari.txt", "x")
    assert "açmadım" in _answer("a.zip", escaping.getvalue())
    assert _answer("a.csv", b"a,b\n1,2\n") == "" and "Boş bir mesaj" in asyncio.run(upload_answers.refusal(None, "   \n "))


def test_a_broken_history_is_not_a_server_error():
    assert followup.sound("[" * 100_000 + "]" * 100_000) == "[]" and followup.sound("{oops") == "[]" and followup.sound('[{"role": "user"}]') != "[]"


def test_a_nested_zip_is_read():
    inner = _zip(**{"gizli__txt": "gizli sayi 42"})
    import extract

    said = zip_facts.read("dis.zip", _zip(**{"ic__zip": inner, "oku__txt": "x"}), extract.extract_zip_text)
    assert "sayi 42" in said


def test_two_sheets_are_computed_and_added():
    text = "--- Sayfa: Ocak ---\nurun | tutar\na | 100\nb | 150\n--- Sayfa: Şubat ---\nurun | tutar\na | 300\nb | 200"
    said = table_stats.summary(text)
    assert "[Sayfa: Ocak]" in said and "toplam 250" in said and "toplam 500" in said and "bütün sayfaların toplamı 750" in said


def test_plans_sums_and_translations_are_taken_for_what_they_are():
    assert not cad.is_project_build_request("4 haftalık bir koşuya başlama programı yap", None)
    assert not chat_intent.about_the_project_work("5 farklı kitap 3 öğrenciye kaç farklı şekilde dağıtılır?")
    assert "English" in reply_labels.language_note("İngilizceye çevir: 'Ayağını yorganına göre uzat'")
    assert reasoning_mode.needs_thinking("Ali, Veli'den uzun. Can, Ali'den kısa. Uzundan kısaya sırala.")
    assert asyncio.run(reasoning_mode.fastpath("Bir ürüne %20 zam, sonra %20 indirim yapılıyor. 450 TL ise son fiyat kaç TL?", False)) is None


def test_certain_spelling_mistakes_are_found_by_code():
    import tr_spelling

    said = tr_spelling.verified("Şu cümledeki yazım hatalarını düzelt: 'Herşey yolunda gidiyormu diye bende merak ettim'")
    assert '"herşey" -> "her şey"' in said and '"gidiyormu" -> "gidiyor mu"' in said
    assert tr_spelling.mistakes("Yağmur yorumu güzel, kitabımı aldım") == [] and tr_spelling.verified("merhaba") == ""


def test_a_zip_holding_only_another_zip_is_read():
    import extract

    inner = _zip(**{"gizli__txt": "gizli sayi 42"})
    assert "sayi 42" in zip_facts.read("dis.zip", _zip(**{"ic__zip": inner}), extract.extract_zip_text)


def test_a_text_to_summarise_needs_no_sources_and_fixing_a_zip_is_project_work():
    import io as _io

    import research_context

    assert research_context.build("Şu metni en fazla 2 cümlede özetle: 'Toplantıda üç karar alındı, yayın nisana ertelendi ve iki kişi alınacak.'", False) == ([], "")
    upload = UploadFile(_io.BytesIO(b""), filename="p.zip")
    assert cad.is_zip_workspace_request("bu projeyi incele, hatayı bul ve düzeltip zip olarak ver", upload)


def test_no_note_under_a_summary_or_a_remembered_fact():
    summary = "Şu metni özetle: 'Toplantıda mobil uygulamanın yayını ertelendi ve eski sunucu kapatılacak.'"
    assert not chat_intent.about_the_project_work(summary)
    assert not chat_intent.claims_an_action("Pamuk'un yaşını kaydettim.", "Benim kedimin adı Pamuk, 3 yaşında.")
    assert chat_intent.claims_an_action("Dosyayı kaydettim.", "bu dosyayı güncelle")
