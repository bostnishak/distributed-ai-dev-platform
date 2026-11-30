"""Rules the platform enforces itself in a generated service: the same booking twice, and no field nobody asked for."""

import asyncio

import pytest

import service_builder
import service_unique

pytestmark = pytest.mark.integration

_RES = [{"name": "patients", "fields": {"name": "string"}}, {"name": "appointments", "fields": {"patient_name": "string", "doctor_name": "string", "date": "string", "time": "string"}}]


@pytest.mark.parametrize(("said", "fields"), [
    ("randevu servisi: aynı saate iki randevu verilemesin", ["date", "time"]),
    ("aynı doktora aynı saatte ikinci randevu alınamasın", ["date", "time", "doctor_name"]),
    ("randevular çakışmasın... çakışma olmasın", ["date", "time"]),
])
def test_a_double_booking_rule_is_read_from_the_words(said, fields):
    assert service_unique.detect(said, _RES) == [{"resource": "appointments", "fields": fields}]
    assert service_builder._RULE_RE.search(said)


def test_no_rule_is_invented():
    assert service_unique.detect("randevu servisi yaz", _RES) == []
    assert service_unique.detect("aynı renkte iki buton olmasın", [{"name": "buttons", "fields": {"label": "string"}}]) == []


def test_a_stock_field_nobody_asked_for_is_dropped():
    async def model(_instruction, _ask):
        return '{"title": "Randevu", "resources": [{"name": "patients", "fields": {"name": "string", "stock": "integer"}}]}'

    plain = asyncio.run(service_builder.plan_contract("hasta randevu servisi yaz", model))
    assert "stock" not in plain.resources
    stocked = asyncio.run(service_builder.plan_contract("hasta ve ilaç stok servisi yaz", model))
    assert "stock" in stocked.resources
