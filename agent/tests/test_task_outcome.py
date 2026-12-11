"""A task whose model call fails is reported as failed, never as a finished result; speed comes from Ollama or not at all."""

import asyncio
import json

import httpx
import pytest

import agent
from agent import Settings

pytestmark = pytest.mark.unit

SETTINGS = Settings(
    agent_id="uye5", member_name="Deneme", model="qwen2.5-coder:7b",
    master_url="http://master:8000", agent_token="secret", ollama_url="http://127.0.0.1:9", mode="node",
)


_REAL_CLIENT = httpx.AsyncClient


def _ollama(handler):
    real = _REAL_CLIENT

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    return client


def test_ollama_connection_error_is_a_failed_task(monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("Connection refused", request=request)

    monkeypatch.setattr(agent.httpx, "AsyncClient", _ollama(refuse))
    outcome = asyncio.run(agent.execute_task(SETTINGS, {"id": 1, "type": "backend", "title": "API"}))
    assert outcome.ok is False
    assert outcome.output.startswith("HATA")
    assert outcome.tokens_per_second is None


def test_an_empty_answer_is_a_failed_task(monkeypatch):
    monkeypatch.setattr(agent.httpx, "AsyncClient", _ollama(lambda r: httpx.Response(200, json={"response": "  "})))
    assert asyncio.run(agent.execute_task(SETTINGS, {"id": 2, "type": "backend"})).ok is False


def test_speed_is_ollamas_own_measure_or_none(monkeypatch):
    measured = {"response": "kod", "eval_count": 100, "eval_duration": 2_000_000_000, "total_duration": 2_500_000_000}
    monkeypatch.setattr(agent.httpx, "AsyncClient", _ollama(lambda r: httpx.Response(200, json=measured)))
    outcome = asyncio.run(agent.execute_task(SETTINGS, {"id": 3, "type": "backend"}))
    assert outcome.ok and outcome.tokens_per_second == pytest.approx(50.0) and outcome.generation_ms == 2500
    monkeypatch.setattr(agent.httpx, "AsyncClient", _ollama(lambda r: httpx.Response(200, json={"response": "bir iki üç"})))
    assert asyncio.run(agent.execute_task(SETTINGS, {"id": 4, "type": "backend"})).tokens_per_second is None  # no word-count guess


def test_the_loop_sends_failed_when_the_model_call_fails(monkeypatch):
    sent = []

    def handler(request):
        if "/api/generate" in request.url.path:
            raise httpx.ConnectError("Connection refused", request=request)
        if request.url.path.endswith("/tasks/next"):
            return httpx.Response(200, json={"id": 7, "type": "backend", "title": "API"})
        if request.url.path.endswith("/result"):
            sent.append(json.loads(request.content))
            raise asyncio.CancelledError
        return httpx.Response(204)

    monkeypatch.setattr(agent.httpx, "AsyncClient", _ollama(handler))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(agent.task_pull_loop(SETTINGS, sleep=lambda _s: asyncio.sleep(0)))
    assert sent and sent[0]["status"] == "failed"


def test_a_benchmark_uses_the_question_the_master_sent(monkeypatch):
    asked = []

    def handler(request):
        asked.append(json.loads(request.content)["prompt"])
        return httpx.Response(200, json={"response": "42"})

    monkeypatch.setattr(agent.httpx, "AsyncClient", _ollama(handler))
    outcome = asyncio.run(agent.execute_task(SETTINGS, {"id": 9, "type": "benchmark", "details": {"question": "6*7?"}}))
    assert outcome.ok and asked == ["6*7?"]


def test_the_agent_starts_alone_from_a_folder_with_spaces_and_turkish_letters(tmp_path):
    """Members copy only agent/; it must start without master/ and without PYTHONPATH (audit finding 6)."""
    import os
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    folder = tmp_path / "Ajan Klasörü ğüşİ"
    folder.mkdir()
    for source in Path(__file__).resolve().parent.parent.glob("*.py"):
        shutil.copy(source, folder / source.name)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "AGENT_ID", "MEMBER_NAME", "MODEL", "MASTER_URL", "AGENT_TOKEN")}
    done = subprocess.run([sys.executable, str(folder / "agent.py")], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60, check=False)
    assert "ModuleNotFoundError" not in done.stderr and "Eksik ayar" in done.stderr + done.stdout
