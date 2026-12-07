"""Starting the capability exam from the agents page, and how far it got; one model at a time, since they share one card."""

from __future__ import annotations

import threading
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import ai_team
import db
import model_exam

router = APIRouter(prefix="/api/eval/exam", tags=["eval"])
STATE: dict[str, Any] = {"running": False, "now": "", "queue": [], "done": [], "failed": []}
_LOCK = threading.Lock()


class ExamRequest(BaseModel):
    agent_id: str | None = None  # None: every agent, then the models the team uses
    team: bool = True


def _targets(request: ExamRequest) -> list[tuple[str | None, str]]:
    """(agent id or None for a team model, model)."""
    agents = db.list_agents()
    if request.agent_id:
        chosen = [a for a in agents if a["agent_id"] == request.agent_id]
        if not chosen:
            raise HTTPException(status_code=404, detail="Ajan bulunamadı.")
        return [(a["agent_id"], a["model"]) for a in chosen]
    out = [(a["agent_id"], a["model"]) for a in agents]
    if request.team:
        have = {m for _, m in out}
        out += [(None, name) for name in dict.fromkeys(m["model"] for m in ai_team.roster()) if name not in have]
    return out


def _work(targets: list[tuple[str | None, str]]) -> None:
    try:
        for agent_id, model in targets:
            STATE["now"] = model
            try:
                result = model_exam.run(model, lambda line: STATE.update(now=line))
            except (OSError, RuntimeError, ValueError, TimeoutError) as exc:  # one model that cannot be examined does not stop the others
                STATE["failed"].append({"model": model, "agent_id": agent_id, "error": str(exc)[:300]})
                continue
            if agent_id:
                session = db.create_eval_session()
                for dimension, part in result.items():
                    db.save_agent_score(agent_id, session, dimension, part["score"], {"model": model, "items": part["items"], "source": "model_exam"})
            STATE["done"].append({"model": model, "agent_id": agent_id, **{k: v["score"] for k, v in result.items()}})
    finally:
        with _LOCK:
            STATE.update(running=False, now="", queue=[])


@router.post("")
def start(request: ExamRequest) -> dict[str, Any]:
    targets = _targets(request)
    with _LOCK:
        if STATE["running"]:
            raise HTTPException(status_code=409, detail=f"Sınav sürüyor: {STATE['now']}")
        STATE.update(running=True, now="", queue=[m for _, m in targets], done=[], failed=[])
    threading.Thread(target=_work, args=(targets,), daemon=True, name="model-exam").start()
    return STATE


@router.get("")
def status() -> dict[str, Any]:
    return {**STATE, "scores": model_exam.load_scores(), "team": ai_team.roster()}
