"""Backend requests are recognised, get a contract, a skeleton with a database, and only proven business rules."""

import asyncio

import pytest

import assistant_cad_cnc as cad
import service_builder
import service_kit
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


_STOCK = service_builder.crud_contract("Stok", [{"name": "products", "fields": {"name": "string", "stock": "integer"}}])
_ANSWER = (
    "```python\ndef check(resource, record, others, db):\n    return 'eksi' if record['stock'] < 0 else None\n```\n"
    '```json\n{"refused": [{"resource": "products", "record": {"name": "a", "stock": -1}}]}\n```'
)


def _rules(tmp_path, monkeypatch, reports, answer=_ANSWER):
    service_kit.install(tmp_path, "python", "crud")
    results = iter(reports)
    monkeypatch.setattr(service_run, "verify", lambda *_a: next(results))

    async def generate(_ask):
        return answer

    async def run():
        return [e async for e in service_builder.write_rules(tmp_path, "stok eksi olamaz", _STOCK, service_run.LANGUAGES["python"], generate)]

    return asyncio.run(run())[-1]


def test_a_rule_is_kept_only_when_the_checks_pass(tmp_path, monkeypatch):
    last = _rules(tmp_path, monkeypatch, [(False, "FAIL x"), (True, "SONUC 20/20")])
    assert last["kept"] and "eksi" in (tmp_path / "rules.py").read_text(encoding="utf-8") and (tmp_path / "refused.json").is_file()


def test_a_rule_that_never_passes_is_removed(tmp_path, monkeypatch):
    last = _rules(tmp_path, monkeypatch, [(False, "FAIL x")] * 3)
    assert not last["kept"] and "return None" in (tmp_path / "rules.py").read_text(encoding="utf-8") and not (tmp_path / "refused.json").exists()


def test_an_answer_without_examples_proves_nothing(tmp_path, monkeypatch):
    last = _rules(tmp_path, monkeypatch, [], answer="```python\ndef check(*_a):\n    return None\n```")
    assert not last["kept"]


def test_database_words_choose_the_schema_files(tmp_path):
    assert service_builder.dialects_of("PostgreSQL ile stok servisi") == ["postgres"]
    assert service_builder.dialects_of("mysql veritabanı olsun") == ["mysql", "sqlite"]
    assert service_builder.dialects_of("stok servisi") == []
    assert service_builder.wants_service("kütüphane için sqlite veritabanı oluştur")
    written = service_kit.write_database_files(tmp_path, service_kit.tables_of("crud", _STOCK.resources), ["postgres", "mysql", "sqlite"], "python")
    assert written == ["db/schema.postgres.sql", "db/schema.mysql.sql", "db/schema.sqlite.sql", "docker-compose.yml"]
    import sqlite3

    connection = sqlite3.connect(":memory:")
    connection.executescript((tmp_path / "db/schema.sqlite.sql").read_text(encoding="utf-8"))
    assert connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [("products",)]
    assert "BIGINT" in (tmp_path / "db/schema.postgres.sql").read_text(encoding="utf-8")
    assert "DB_PASSWORD" in (tmp_path / "docker-compose.yml").read_text(encoding="utf-8")


def test_missing_sign_in_and_rules_are_said_for_other_languages():
    notes = service_builder._notes("go ile üyelik olan stok servisi, stok eksi olamaz", _STOCK, service_run.LANGUAGES["go"])
    assert len(notes) == 2 and all(n.startswith("Eksik") for n in notes)


def test_a_gap_the_platform_fills_is_said():
    async def nothing(_instruction, _ask):
        return "{}"

    contract = asyncio.run(service_builder.plan_contract("bir servis yaz", nothing))
    assert contract.assumed.startswith("Varsayım") and "records" in contract.resources
    import panel_plan

    assert panel_plan.is_generic(panel_plan.compose("x sitesi", {})) and not panel_plan.is_generic("Ekranlar: A, B, C.")
