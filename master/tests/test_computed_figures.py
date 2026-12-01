"""Figures the platform computes itself: table totals of an upload and the sums of an invoice."""

import pytest

import doc_money
import table_stats

pytestmark = pytest.mark.integration


def test_a_total_row_and_an_empty_row_are_not_records():
    text = "tarih | satis\n2026-01-01 | 100\n2026-01-02 | 200\nTOPLAM | 300\n | \n\n### Profil | x"
    said = table_stats.summary(text)
    assert "toplam 300," in said and "(2 satır" in said and "toplam satırı" in said


def test_every_row_of_a_long_table_is_added():
    rows = "\n".join(f"{n} | {'İzmir' if n % 3 == 0 else 'Ankara'} | {n % 97}" for n in range(200_000))
    said = table_stats.summary("id | sehir | tutar\n" + rows)
    assert "(200000 satır" in said and "Ankara: 6.399.613" in said and "İzmir: 3.199.806" in said


def test_an_invoice_is_added_up_by_the_platform():
    blocks = [
        {"type": "table", "headers": ["Ürün Adı", "Birim Fiyat (TL)", "Adet", "Alt Toplam (TL)"], "rows": [["Klavye", "750", "2", "1.500"], ["Monitör", "4.200", "1", "9.999"], ["Kablo", "80", "5", "400"]]},
        {"type": "para", "text": "Fatura Toplamı: 7233.34 TL."},
        {"type": "table", "headers": ["Açıklama", "Tutar (TL)"], "rows": [["Toplam Ürün Bedeli", "6.200,00"], ["KDV (%20)", "1.033,34"]]},
        {"type": "para", "text": "Ödeme 15 gün içinde yapılır."},
    ]
    done = doc_money.apply(blocks, "fatura oluştur: 2 adet klavye 750 TL, 1 monitör 4200 TL, 5 kablo 80 TL, KDV %20")
    assert [r[3] for r in done[0]["rows"]] == ["1.500,00", "4.200,00", "400,00"]
    assert done[1]["rows"] == [["Ara toplam (KDV hariç)", "6.100,00"], ["KDV (%20)", "1.220,00"], ["Genel toplam", "7.320,00"]]
    assert [b["type"] for b in done] == ["table", "table", "para"] and "7233" not in str(done)


def test_tax_included_prices_are_taken_apart():
    blocks = [{"type": "table", "headers": ["Ürün", "Adet", "Birim fiyat"], "rows": [["A", "1", "120"]]}]
    done = doc_money.apply(blocks, "KDV dahil teklif hazırla, KDV %20")
    assert done[1]["rows"] == [["Ara toplam (KDV hariç)", "100,00"], ["KDV (%20)", "20,00"], ["Genel toplam", "120,00"]]


def test_a_short_cv_request_is_laid_out_from_its_own_facts():
    import doc_cv

    invented = [{"type": "para", "text": "E-posta: ece@email.com. MongoDB biliyorum."}]
    done = str(doc_cv.apply(invented, "yazılım mühendisi stajı için cv hazırla pdf: adım Ece Demir, Python ve React biliyorum"))
    assert "Ece Demir" in done and "'Python', 'React'" in done and "doldurun" in done and "MongoDB" not in done and "@" not in done


def test_a_cv_keeps_only_what_the_person_said():
    import doc_cv

    blocks = [{"type": "heading", "text": "Yetkinlik"},
              {"type": "table", "headers": ["Yetkinlik", "Seviye"], "rows": [["Python", "İleri"]]},
              {"type": "para", "text": "Lisans eğitimimi tamamladım. Python ve React biliyorum."}]
    done = doc_cv.apply(blocks, "staj için cv hazırla: adım Ece Demir, Python ve React biliyorum. " + "Okulda web programlama dersinde ödevler yaptım ve takım çalışmasını seviyorum. " * 4)
    assert done[1]["headers"] == ["Yetkinlik"] and "Lisans" not in str(done) and "React biliyorum" in str(done) and done[-1] == doc_cv.BLANK


def test_a_zip_is_counted_even_when_it_cannot_be_read():
    import io
    import zipfile

    import zip_facts

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for n in range(6000):
            archive.writestr(f"f/{n}.py", "")

    def refused(_raw):
        raise ValueError("çok fazla dosya")

    said = zip_facts.read("a.zip", buffer.getvalue(), refused)
    assert "Toplam 6000 dosya" in said and ".py: 6000" in said and "OKUNMADI" in said


def test_a_download_link_to_nothing_is_noticed():
    import chat_intent

    assert chat_intent.dead_link("[indir](/api/assistant/media/yok-boyle-bir-dosya.docx)") and not chat_intent.dead_link("bağlantı yok")


def test_the_platforms_own_check_is_not_a_false_claim():
    import asyncio
    import json

    import chat_intent

    async def answer():
        for piece in ("```python\ndef f(): pass\n```", "\n\n---\n⚠ **Doğrulama:** kodu çalıştırdım ama testler geçmedi."):
            yield "data: " + json.dumps({"type": "token", "content": piece}) + "\n\n"
        yield "data: " + json.dumps({"type": "done", "task_type": "kod"}) + "\n\n"

    async def run():
        return "".join([chunk async for chunk in chat_intent.honest(answer(), "roman_to_int yaz")])

    assert "hiçbir işlem" not in json.loads(json.dumps(asyncio.run(run())))


def test_what_cannot_be_built_is_said(tmp_path):
    import capability

    assert "3 boyutlu" in capability.refusal("tarayıcıda 3 boyutlu uzay savaşı oyunu yap") and capability.refusal("tarayıcıda 3 boyutlu araba yarışı oyunu yap") == "" and capability.refusal("2 boyutlu yılan oyunu yap") == ""
    assert capability.NO_NETWORK in capability.before("çok oyunculu bir satranç oyunu yap")
    assert capability.NOT_A_PHONE_APP in capability.before("iPhone için su içme hatırlatan mobil uygulama yap")
    (tmp_path / "app.js").write_text("const x = 1;", encoding="utf-8")
    assert capability.NO_REMINDER in capability.after("su içmeyi hatırlatan uygulama", tmp_path)


def test_a_return_outside_a_function_in_a_page_is_a_syntax_error(tmp_path):
    import shutil

    import workspace_checks

    if not shutil.which("node"):
        pytest.skip("node yok")
    (tmp_path / "index.html").write_text("<script>const a = 1;\nif (a) { return; }</script>", encoding="utf-8")
    assert "Illegal return" in workspace_checks.js_syntax_problem(tmp_path)[1]


def test_a_one_row_sheet_still_counts_towards_the_total():
    text = "--- Sayfa: Ocak ---\nurun | adet | fiyat | tutar\nkalem | 10 | 5 | =B2*C2\ndefter | 4 | 20 | =B3*C3\n--- Sayfa: Subat ---\nurun | adet | fiyat\ncanta | 3 | 250"
    said = table_stats.summary(text)
    assert "BÜTÜN SAYFALAR TOPLAMI 880" in said
