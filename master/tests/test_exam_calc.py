"""Exam calculators: recognised, built from a researched structure, and the arithmetic is right in a real browser."""

import pytest

import assistant_cad_cnc as cad
import exam_calc

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("said", [
    "gerçekten kullanacağım bir KPSS net hesaplayıcı yapar mısın, önce sınavın puan sistemini araştır",
    "TYT net hesaplama sitesi istiyorum", "ALES için puan hesaplayan bir uygulama yap",
])
def test_calculator_requests_are_builds(said):
    assert exam_calc.wants(said) and cad.is_project_build_request(said, None) and cad.is_app_spec(said)


@pytest.mark.parametrize("said", ["KPSS neti nasıl hesaplanır", "TYT'de kaç net lazım", "hesap makinesi yap", "net bir cevap ver"])
def test_questions_are_not(said):
    assert not exam_calc.wants(said)


def test_the_penalty_comes_from_the_words_used():
    assert exam_calc.penalty_in("Sınavda 4 yanlış 1 doğruyu götürür.") == 4
    assert exam_calc.penalty_in("dört yanlış, bir doğruyu siler: 4 yanlış 1 doğru") == 4
    assert exam_calc.penalty_in("3 yanlış 1 doğru") == 3
    assert exam_calc.penalty_in("Yanlış cevaplar doğruları götürmez.") == 0
    assert exam_calc.penalty_in("Sınav 120 sorudur.") is None


_DATA = {"exam": "KPSS", "penalty": 0, "sections": [{"name": "Genel Yetenek", "questions": 60}, {"name": "Genel Kültür", "questions": 60}, {"name": "x", "questions": "çok"}]}


def test_unproven_numbers_are_marked_and_sources_beat_the_model():
    spec = exam_calc.spec_from(_DATA, "Genel Yetenek testi 60 soru. 4 yanlış 1 doğruyu götürür.", "KPSS net hesaplayıcı yap")
    assert spec["penalty"] == 4 and not spec["penalty_unverified"] and len(spec["sections"]) == 2
    assert not spec["sections"][0]["unverified"]
    assert exam_calc.spec_from(_DATA, "", "x")["sections"][0]["unverified"]
    assert exam_calc.spec_from({"sections": []}, "", "x") is None


def test_the_page_computes_net_and_refuses_impossible_counts(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    spec = exam_calc.spec_from(_DATA, "60 soru; 4 yanlış 1 doğruyu götürür", "x")
    exam_calc.write(tmp_path, spec, [{"title": "k", "url": "https://example.test/a"}])
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("tarayıcı yok")
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((tmp_path / "index.html").as_uri())
        for field, value in (("d0", "40"), ("y0", "10"), ("d1", "30"), ("y1", "6")):
            page.fill(f"#{field}", value)
        total = page.inner_text("#total")
        page.click("#save")
        saved = page.inner_text("#history")
        page.fill("#y0", "30")
        refused, disabled = page.inner_text("#problem"), page.is_disabled("#save")
        browser.close()
    assert not errors and total == "66" and "66 net" in saved
    assert "geçemez" in refused and disabled
