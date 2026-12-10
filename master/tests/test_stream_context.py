"""A chat stream keeps one context across its steps, and a service asked for in any language is built as a service."""

import asyncio
import contextvars
import json

import pytest

import chat_queue
import context_pins
import revise_chat
import service_builder

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _ollama_up(monkeypatch):
    """These tests are about the stream itself; whether this machine runs Ollama (CI does not) must not add a line."""
    monkeypatch.setattr(chat_queue, "_ollama_down", lambda: False)

_VAR: contextvars.ContextVar[str] = contextvars.ContextVar("stream_test", default="")


def test_a_context_variable_set_in_the_first_step_can_be_reset_in_the_last():
    async def source():
        token = _VAR.set("kur")
        try:
            yield _VAR.get()
            yield _VAR.get()
        finally:
            _VAR.reset(token)

    async def read():
        return [chunk async for chunk in chat_queue.with_queue_notice(source())]

    assert asyncio.run(read()) == ["kur", "kur"]


@pytest.mark.parametrize(("said", "wanted"), [
    ("kitap stok takibi için python ile mysql veritabanlı bir REST servisi oluştur", True),
    ("python ile ödeme servisi yaz", True),
    ("python ile veritabanlı masaüstü programı yaz", False),
    ("veritabanlı bir yılan oyunu yap", False),
])
def test_which_requests_are_services(said, wanted):
    assert service_builder.wants_service(said) is wanted


def test_a_project_and_every_request_are_remembered_after_hundreds_of_messages():
    history = [{"role": "user", "text": "kitap servisi kur"}, {"role": "assistant", "text": "kuruldu", "workspace": {"workspace": {"id": "ilk-proje"}}}]
    for number in range(1, 151):
        history += [{"role": "user", "text": f"revize {number}: başlık mavi olsun"}, {"role": "assistant", "text": "uygulandı"}]
    assert revise_chat.last_workspace_id(json.dumps(history)) == "ilk-proje"
    remembered = context_pins.journal(history, 16)
    assert "1. kitap servisi kur" in remembered and "revize 1:" in remembered and "revize 140:" in remembered
    assert len(remembered) < 9000 and context_pins.journal(history[:10], 16) == ""


def test_a_long_silence_is_filled_with_a_sign_of_life(monkeypatch):
    monkeypatch.setattr(chat_queue, "_QUIET_S", 0.05)
    monkeypatch.setattr(chat_queue, "_ollama_down", lambda: False)

    async def source():
        yield "a"
        await asyncio.sleep(0.2)
        yield "b"

    async def read():
        return [chunk async for chunk in chat_queue.with_queue_notice(source())]

    chunks = asyncio.run(read())
    assert chunks[0] == "a" and chunks[-1] == "b" and any("Hâlâ çalışıyorum" in c for c in chunks[1:-1])
