"""A team job asked in the chat goes to the agents, exactly like a requirements document on the New Project page.

A long requirements text, or a build request that names the agents or the team, becomes a project: the master splits it
into tasks and every task goes to the member whose model suits it best, over Tailscale, or to that member's stand-in on
this computer when the member is not connected. The chat follows the tasks as they move.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import db
import local_standin

_TEAM_RE = re.compile(r"\b(ajanlar\w*|ekip\w*|takım\w*|dağıtık|toplu(?:ca)?|bütün ajanlar|tüm ajanlar)\b", re.IGNORECASE)
_BUILD_RE = re.compile(r"\b(yap\w*|geliştir\w*|oluştur\w*|kodla\w*|hazırla\w*|yaz\w*|istiyorum)\b", re.IGNORECASE)
_DOCUMENT_RE = re.compile(r"gereksinim|kullanıcı|modül|sistem|ekran|rapor", re.IGNORECASE)
LONG_DOCUMENT = 1500
_WATCH_SECONDS, _POLL = 3600, 10


def wants(prompt: str, has_file: bool) -> bool:
    if has_file:
        return False
    named = bool(_TEAM_RE.search(prompt) and _BUILD_RE.search(prompt))
    return named or (len(prompt) >= LONG_DOCUMENT and len(_DOCUMENT_RE.findall(prompt)) >= 3)


def _who(agent_id: str | None, agents: dict[str, dict[str, Any]]) -> str:
    if not agent_id or agent_id not in agents:
        return "henüz atanmadı"
    agent = agents[agent_id]
    where = "bu bilgisayarda, yerel yedek" if local_standin.is_standin(agent_id) else "Tailscale ile kendi bilgisayarında"
    return f"{agent['member_name']} ({agent['model']}, {where})"


def _line(task: dict[str, Any], agents: dict[str, dict[str, Any]]) -> str:
    return f"- #{task['id']} **{task.get('type')}** {task.get('title', '')[:60]}: {task['status']} → {_who(task.get('assigned_to'), agents)}\n"


async def stream(prompt: str) -> AsyncIterator[str]:
    import projects_api

    name = " ".join(re.findall(r"\w+", prompt)[:5]).capitalize() or "Sohbetten proje"
    project_id = db.create_project(name, prompt, None)
    yield f"### Ekip işi: **{name}**\nMaster isteği görevlere bölüyor; her görev ona en uygun ajana gidecek.\n\n"
    await projects_api.run_analysis(project_id)
    project = db.get_project(project_id) or {}
    if project.get("status") == "failed":
        yield f"Analiz başarısız: {project.get('error') or 'bilinmeyen hata'}\n"
        return
    seen: dict[int, tuple[str, str | None]] = {}
    until = time.monotonic() + _WATCH_SECONDS
    while time.monotonic() < until:
        agents = {a["agent_id"]: a for a in db.list_agents()}
        tasks = db.list_tasks(project_id)
        for task in tasks:
            state = (task["status"], task.get("assigned_to"))
            if seen.get(task["id"]) != state:
                seen[task["id"]] = state
                yield _line(task, agents)
        if tasks and all(t["status"] in ("done", "failed", "cancelled") for t in tasks):
            done = sum(t["status"] == "done" for t in tasks)
            yield f"\n**Bitti:** {done}/{len(tasks)} görev tamamlandı. Ayrıntılar ve kod: Projeler sayfası, proje #{project_id}.\n"
            return
        await asyncio.sleep(_POLL)
    yield f"\nGörevler hâlâ sürüyor; takip için Projeler sayfasında proje #{project_id}.\n"


async def events(prompt: str, sse_event: Any) -> AsyncIterator[str]:
    """The chat's event stream for a team job."""
    async for piece in stream(prompt):
        yield sse_event({"type": "token", "content": piece})
    yield sse_event({"type": "done", "model": "ajan-ekibi", "task_type": "proje"})
