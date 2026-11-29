"""Backend requests are recognised, get a contract with the platform's own test, and attempts are repaired."""

import asyncio

import pytest

import assistant_cad_cnc as cad
import service_builder
import service_run

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("said", ["bana bir ödeme altyapısı oluştur", "ödeme altyapısı istiyorum backend olsun", "go ile bir ödeme API'si yaz",
                                  "node.js ile stok takip REST API oluştur", "java ile banka hesap servisi yaz", "C# ile kütüphane api projesi yap"])
def test_backend_requests_are_recognised(said):
    assert service_builder.wants_service(said) and cad.is_project_build_request(said, None)


@pytest.mark.parametrize("said", ["ödeme sayfası olan bir web sitesi yap", "REST API nedir", "stok takip paneli yap", "arabamı servise götüreceğim"])
def test_pages_and_questions_are_not_services(said):
    assert not service_builder.wants_service(said)


def test_payment_requests_get_the_fixed_contract_and_others_a_resource_list():
    async def answer(_instruction, _ask):
        return '{"title": "Stok Servisi", "resources": [{"name": "Products", "fields": {"ad": "string", "adet": "integer", "id": "integer", "x": "tarih"}}, {"name": "health", "fields": {"a": "string"}}]}'

    paying = asyncio.run(service_builder.plan_contract("ödeme altyapısı kur", answer))
    assert paying.kind == "payment" and "Idempotency-Key" in paying.text and "tok_decline" in paying.test
    stock = asyncio.run(service_builder.plan_contract("stok servisi yaz", answer))
    assert stock.title == "Stok Servisi" and '"products"' in stock.resources and "health" not in stock.resources and "tarih" not in stock.resources
    assert "POST /products" in stock.text


def test_a_failing_attempt_is_sent_back_with_the_report_and_the_best_one_stays(tmp_path, monkeypatch):
    reports = iter([(False, "FAIL a\nSONUC 10/20"), (False, "DERLEME HATASI:\nx"), (True, "SONUC 20/20")])
    monkeypatch.setattr(service_run, "verify", lambda *_a: next(reports))
    asked, codes = [], iter(["```py\nbir\n```", "```py\niki\n```", "```py\nuc\n```"])

    async def generate(ask):
        asked.append(ask)
        return next(codes)

    async def run():
        return [e async for e in service_builder.write_service(tmp_path, "ödeme", service_builder.payment_contract(), service_run.LANGUAGES["python"], generate)]

    events = asyncio.run(run())
    assert events[-1]["passed"] and (tmp_path / "app.py").read_text(encoding="utf-8") == "uc\n"
    assert "SONUC 10/20" in asked[1] and "bir" in asked[2] and "SONUC 10/20" in asked[2]  # the best attempt is what gets repaired
