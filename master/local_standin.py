"""A team member's agent that is not connected is stood in for on this computer, with the same model.

The real agent always wins: as soon as it sends a heartbeat over Tailscale, its stand-in stops taking work. The stand-in
competes through the same selection algorithm, so a task still goes to the member whose model suits it best. Every task
a stand-in runs is logged here as "[yerel yedek]", and its result is stored under that member's agent like any other.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx

import config
import db

log = logging.getLogger(__name__)
REAL_SEEN: dict[str, float] = {}  # agent id -> when its own computer last sent a heartbeat
REAL_FRESH_SECONDS = 60
_START_DELAY, _STEP = 40.0, 15.0
_PROMPTS = Path(__file__).resolve().parent.parent / "agent" / "task_prompts.py"
_running: set[str] = set()


def enabled() -> bool:
    return os.environ.get("STANDIN", "on").strip().lower() != "off" and "PYTEST_CURRENT_TEST" not in os.environ


def heard_from(agent_id: str) -> None:
    REAL_SEEN[agent_id] = time.monotonic()


def is_real(agent_id: str) -> bool:
    return time.monotonic() - REAL_SEEN.get(agent_id, -1e9) < REAL_FRESH_SECONDS


def is_standin(agent_id: str) -> bool:
    return agent_id in _running


def _prompt_for(task: dict[str, Any]) -> str:
    spec = importlib.util.spec_from_file_location("agent_task_prompts", _PROMPTS)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module._build_task_prompt(task)


async def _installed() -> set[str]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            models = (await client.get(f"{config.OLLAMA_URL}/api/tags")).json().get("models", [])
    except (httpx.HTTPError, OSError, ValueError):
        return set()
    names = {str(m.get("name")) for m in models}
    return names | {name.removesuffix(":latest") for name in names}


async def _run(model: str, task: dict[str, Any]) -> tuple[str, float | None, int | None]:
    """The member's own model, through the gateway like every other model call of the master: (text, tokens/s, ms)."""
    import gateway

    result = await gateway.default_client.chat([{"role": "user", "content": _prompt_for(task)}], model=model, profile="code", num_predict=8000,
                                               timeout_s=900.0, feature="local_standin", max_retries=0)
    latency = int(getattr(result, "latency_ms", 0) or 0)
    return result.content, (getattr(result, "tokens_out", 0) / (latency / 1000) if latency else None), latency or None


async def step() -> bool:
    """Stand in for the members who are away, if there is work; True when a task was run."""
    import tasks_api

    waiting = db.list_unassigned_planned_tasks()
    agents, installed = db.list_agents(), await _installed()
    away = [a for a in agents if not is_real(a["agent_id"]) and a["model"] in installed]
    _running.intersection_update({a["agent_id"] for a in away})
    if not away or not (waiting or any(db.get_next_task_for_agent(a["agent_id"]) for a in away)):
        return False
    for agent in away:  # online for the selection, so the best-suited member is chosen
        db.update_heartbeat(agent["agent_id"], "idle")
        _running.add(agent["agent_id"])
    for agent in away:
        task = await asyncio.to_thread(tasks_api.next_task, agent["agent_id"], None, None)
        if isinstance(task, dict):
            log.info("[yerel yedek] %s (%s) görev #%s %s aldı; ajanı bağlı değil, bu bilgisayarda çalışıyor", agent["member_name"], agent["model"], task["id"], task.get("type"))
            db.update_heartbeat(agent["agent_id"], "busy")
            try:
                output, speed, took = await _run(agent["model"], task)
                status = "done" if output.strip() else "failed"
            except (httpx.HTTPError, OSError, ValueError, RuntimeError) as exc:
                output, speed, took, status = f"HATA: Görev yürütülemedi — {exc}", None, None, "failed"
            await asyncio.to_thread(tasks_api.submit_result, task["id"], tasks_api.TaskResultRequest(status=status, output=output, tokens_per_second=speed, generation_ms=took), None)
            db.update_heartbeat(agent["agent_id"], "idle")
            log.info("[yerel yedek] %s görev #%s bitti (%s)", agent["member_name"], task["id"], status)
            return True
    return False


async def loop() -> None:
    await asyncio.sleep(_START_DELAY)  # real agents first get the chance to say they are there
    while True:
        try:
            if not await step():
                await asyncio.sleep(_STEP)
        except (httpx.HTTPError, OSError, ValueError, KeyError, RuntimeError):
            log.exception("yerel yedek ajan adımı başarısız")
            await asyncio.sleep(_STEP)
