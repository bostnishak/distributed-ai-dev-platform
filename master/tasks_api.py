"""Task distribution queue API.

Agents poll for their next task and submit results via these endpoints.
Both endpoints require AGENT_TOKEN.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import subprocess
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

import conflict_detector
import db
import project_repo
import review_scheduler
import scheduler
import validation as val_module
from agents_api import require_agent_auth, require_agent_token
from audit_log import AuditTrail
from benchmarks import BENCHMARK_BY_ID, aggregate_dimension_scores, score_response
from kvstore import PersistentSet
from selection import select_agent

router = APIRouter(tags=["tasks"])
log = logging.getLogger("tasks_api")

_STATE: dict[str, Any] = {"running": False, "lease_task": None}


async def _expire_leases_loop() -> None:
    if _STATE["running"]:
        return
    _STATE["running"] = True
    while True:
        try:
            expired = db.expire_stale_leases()
            if expired:
                log.info("Expired %d stale task leases.", expired)
        except (sqlite3.Error, OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
            log.warning("Lease expiry error: %s", exc)
        await asyncio.sleep(60)


def start_lease_expiry() -> None:
    _STATE["lease_task"] = asyncio.create_task(_expire_leases_loop())


# Endpoint: next task polling for agents

@router.get("/api/agents/{agent_id}/tasks/next")
def next_task(
    agent_id: str,
    background_tasks: BackgroundTasks,
    caller_agent_id: str | None = Depends(require_agent_auth),
):
    """Return the next planned task assigned to this agent, or auto-assign one (SEC-18 ownership)."""
    _ = background_tasks
    if caller_agent_id and caller_agent_id != agent_id:
        AuditTrail().append_event(
            actor=caller_agent_id,
            action="TASK_POLL_OWNERSHIP_DENIED",
            payload={"target_agent_id": agent_id},
        )
        raise HTTPException(status_code=403, detail="Başka bir ajanın görev kuyruğu sorgulanamaz.")
    agent = db.get_agent(agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı.")

    # AJN-05: an agent in maintenance mode receives no new work (tasks already running there are untouched).
    if agent_id in PersistentSet("drained_agents"):
        return Response(status_code=204)

    # First: check if there's already a task assigned to this agent
    task = db.get_next_task_for_agent(agent_id)
    if task:
        return _with_question(task)

    # Auto-assign: find an unassigned task and run selection
    unassigned = db.list_unassigned_planned_tasks()
    if not unassigned:
        return Response(status_code=204)

    # Build scores for all agents
    all_agents = _with_load(db.list_agents())
    all_scores: dict[str, dict[str, float]] = {}
    for a in all_agents:
        scores_data = db.get_agent_scores(a["agent_id"])
        all_scores[a["agent_id"]] = {
            dim: info["score"] for dim, info in scores_data["latest"].items()
        }

    # Try each unassigned task until one can be assigned
    for candidate_task in unassigned:
        task_type = candidate_task.get("type", "")
        tokens = context_tokens(candidate_task)
        author, failed = _excluded(candidate_task)
        selected_id, reason = select_agent(task_type=task_type, task_context_tokens=tokens, available_agents=all_agents,
                                           all_scores=all_scores, exclude_agent_id={*author, *failed})
        if selected_id is None and failed:  # nobody else can take it: the agents that failed it may try again
            selected_id, reason = select_agent(task_type=task_type, task_context_tokens=tokens, available_agents=all_agents,
                                               all_scores=all_scores, exclude_agent_id=author)
        if selected_id == agent_id:
            db.assign_task(candidate_task["id"], agent_id, reason)
            db.log_event("task_assigned", project_id=candidate_task.get("project_id"), agent_id=agent_id,
                         payload={"task_id": candidate_task["id"], "task_type": task_type, "summary": reason.get("summary", "")})
            return _with_question(db.get_task(candidate_task["id"]) or candidate_task)

    return Response(status_code=204)


_CHARS_PER_TOKEN = 3.5  # Turkish and code text with the models' tokenizers, measured roughly
_PROMPT_FRAME_TOKENS = 300  # the role and instruction lines the agent wraps around the task
_ANSWER_TOKENS = 2048  # room the answer needs in the same window


def context_tokens(task: dict) -> int:
    """About how many tokens the task fills in the model's window: what the agent is sent (title, description with any
    code to review, the specification parts in details) plus the frame around it and room for the answer."""
    import json

    sent = f"{task.get('title', '')}\n{task.get('description', '')}\n{json.dumps(task.get('details') or {}, ensure_ascii=False)}"
    return int(len(sent) / _CHARS_PER_TOKEN) + _PROMPT_FRAME_TOKENS + _ANSWER_TOKENS


def _with_load(agents: list[dict]) -> list[dict]:
    """Each agent with the number of open tasks it holds. Stand-ins run one after another on this computer's GPU, so a
    task held by any of them is load for all of them: an idle-looking stand-in would otherwise wait behind the others."""
    import local_standin

    load = db.open_task_counts()
    shared = sum(n for agent_id, n in load.items() if local_standin.is_standin(agent_id))
    return [{**a, "open_tasks": shared if local_standin.is_standin(a["agent_id"]) else load.get(a["agent_id"], 0)} for a in agents]


def _last_assignee(task_id: int) -> str | None:
    """The agent the task was last given to, from the event log."""
    task = db.get_task(task_id) or {}
    for event in db.list_events(limit=500, project_id=task.get("project_id")):  # newest first
        if event.get("event_type") == "task_assigned" and event.get("agent_id") and (event.get("payload") or {}).get("task_id") == task_id:
            return str(event["agent_id"])
    return None


def _excluded(task: dict) -> tuple[set[str], set[str]]:
    """(the author a review must not go to, the agents that already failed this task)."""
    details = task.get("details") or {}
    author: set[str] = set()
    if task.get("type") == "review":  # PB-43: the code's author never reviews it
        who = details.get("exclude_agent_id")
        if not who and details.get("reviewed_task_id"):
            who = (db.get_task(int(details["reviewed_task_id"])) or {}).get("performed_by")
        author = {who} if who else set()
    return author, {a for a in details.get("failed_agents", []) if a}


def _with_question(task: dict) -> dict:
    """A benchmark task carries its question, so the agent needs nothing from the master's code to run it."""
    if task.get("type") != "benchmark":
        return task
    details = dict(task.get("details") or {})
    ids = details.get("benchmark_ids") or ([details["benchmark_id"]] if details.get("benchmark_id") else [])
    found = BENCHMARK_BY_ID.get(ids[0]) if ids else None
    if found and not details.get("question"):
        details["question"] = found["question"]
    return {**task, "details": details}


# Endpoint: task result submission

class FileResult(BaseModel):
    path: str
    content: str


class TaskResultRequest(BaseModel):
    status: str  # "done" | "failed"
    output: str
    files: list[FileResult] | None = None
    tokens_per_second: float | None = None  # Ollama's own measure; None when it did not report one
    generation_ms: int | None = None  # the model's own generation time, apart from the time since assignment


def _verify_task_ownership(task_id: int, task: dict, caller_agent_id: str | None) -> None:
    assigned_to = task.get("assigned_to")
    if caller_agent_id and assigned_to and caller_agent_id != assigned_to:
        AuditTrail().append_event(
            actor=caller_agent_id,
            action="TASK_RESULT_OWNERSHIP_DENIED",
            payload={"task_id": task_id, "assigned_to": assigned_to},
        )
        raise HTTPException(
            status_code=403,
            detail="Bu görev başka bir ajana atanmış; yalnız atanan ajan sonuç gönderebilir.",
        )


def _commit_to_repo(project_id: int, task: dict, files: list[dict]) -> None:
    """PB-32: an accepted result goes into the project's shared git repository under the agent's name."""
    try:
        project = db.get_project(project_id) or {}
        sha = project_repo.commit_task(project_id, project.get("name", ""), task, files)
    except (OSError, subprocess.SubprocessError, sqlite3.Error) as exc:
        log.warning("Task %s could not be committed to the project repository: %s", task.get("id"), exc)
        return
    if sha:
        db.log_event("repo_commit", project_id=project_id, agent_id=task.get("assigned_to"), payload={"task_id": task.get("id"), "commit": sha})


def _postprocess_completed_task(
    task_id: int,
    task: dict,
    task_type: str,
    output: str,
    files: list[dict] | None,
) -> dict:
    ok, msg = val_module.validate_result(task_type, output, files)
    db.update_task_validation(task_id, "ok" if ok else "failed", msg)
    if not ok:
        log.warning("Task %d validation failed (%s): %s — requeuing.", task_id, task_type, msg)
        db.record_failure(task_id, task.get("assigned_to"))
        outcome = db.requeue_task(task_id)
        db.log_event("task_validation_failed", project_id=task.get("project_id"),
                     agent_id=task.get("assigned_to"),
                     payload={"task_id": task_id, "outcome": outcome, "message": msg})
        return {"ok": True, "validation": "failed", "message": msg, "requeue_outcome": outcome}

    project_id = task.get("project_id")
    if files and project_id:
        _commit_to_repo(project_id, task, files)
        conflicts = conflict_detector.detect_and_save(project_id, task_id, files)
        if conflicts:
            db.log_event("conflict_detected", project_id=project_id,
                         agent_id=task.get("assigned_to"),
                         payload={"task_id": task_id, "conflicts": conflicts})

    scheduler.release_after_completion(task_id)
    db.log_event("task_done", project_id=project_id,
                 agent_id=task.get("assigned_to"),
                 payload={"task_id": task_id, "task_type": task_type})
    full_task = db.get_task(task_id)
    if full_task:
        review_scheduler.schedule_review(full_task)
        if task_type == "review":  # PB-42: the review's critical findings become fix tasks, which are reviewed again
            review_scheduler.schedule_fix_tasks(full_task, review_scheduler.critical_findings(output))
    return {"ok": True, "validation": "ok"}


@router.post("/api/tasks/{task_id}/result")
def submit_result(
    task_id: int,
    request: TaskResultRequest,
    caller_agent_id: str | None = Depends(require_agent_auth),
):
    """Agent submits the result for a task it completed (SEC-18: strictly verifies assigned_to ownership)."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Görev bulunamadı.")
    _verify_task_ownership(task_id, task, caller_agent_id)

    files = [f.model_dump() for f in request.files] if request.files else None
    task_type = task.get("type", "")
    if not files and request.status == "done" and task_type != "benchmark":
        files = val_module.extract_files_from_output(task_type, request.output) or None

    status = request.status if request.status in ("done", "failed") else "failed"
    worker = task.get("assigned_to") or caller_agent_id or _last_assignee(task_id)  # a late result (lease cleared by a restart) keeps its author
    agent = db.get_agent(worker or "") or {}
    db.submit_task_result_with_files(
        task_id=task_id,
        status=status,
        output=request.output,
        files=files,
        tokens_per_second=request.tokens_per_second,
        performed_by=worker,
        generation_ms=request.generation_ms,
        performed_model=agent.get("model"),
    )

    _log_performance(task, agent, status == "done", request)
    if status == "failed":  # the agent could not run it (model down, empty answer): another try, by another agent if any
        failed_by = db.record_failure(task_id, task.get("assigned_to"))
        outcome = db.requeue_task(task_id)
        db.log_event("task_failed", project_id=task.get("project_id"), agent_id=task.get("assigned_to"),
                     payload={"task_id": task_id, "outcome": outcome, "failed_agents": failed_by, "message": request.output[:300]})
        return {"ok": True, "validation": "failed", "requeue_outcome": outcome}
    if task_type == "benchmark":
        _score_benchmark_task(task, request.output, request.tokens_per_second)
        return {"ok": True}
    return _postprocess_completed_task(task_id, task, task_type, request.output, files)


def _log_performance(task: dict, agent: dict, success: bool, request: TaskResultRequest) -> None:
    """Every real result also goes to the distributed module's performance log (agent x model x task type)."""
    try:
        from distributed import log_agent_performance

        log_agent_performance(agent_id=task.get("assigned_to") or "?", model=agent.get("model") or "", task_type=task.get("type", ""),
                              success=success, tok_per_sec=request.tokens_per_second or 0.0, latency_ms=request.generation_ms or 0,
                              retries=int(task.get("failures") or 0))
    except (ImportError, sqlite3.Error, OSError, ValueError) as exc:
        log.debug("performance log skipped: %s", exc)


class FixTaskRequest(BaseModel):
    findings: list[str]


@router.post("/api/tasks/{task_id}/fix-tasks", dependencies=[Depends(require_agent_token)])
def create_fix_tasks(task_id: int, request: FixTaskRequest):
    """Spawn fix tasks from a review task's critical findings (PB-42)."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Görev bulunamadı.")
    new_ids = review_scheduler.schedule_fix_tasks(task, request.findings)
    return {"ok": True, "created": new_ids}


@router.post("/api/tasks/{task_id}/cancel")
def cancel_task(task_id: int, caller_agent_id: str | None = Depends(require_agent_auth)):
    """The agent a task is assigned to gives it back; it is requeued for another agent. Nobody else can cancel it."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Görev bulunamadı.")
    if task.get("assigned_to") and caller_agent_id is None:
        raise HTTPException(status_code=403, detail="Görevi iptal eden ajan kendini bildirmeli (X-Agent-Id).")
    _verify_task_ownership(task_id, task, caller_agent_id)
    db.requeue_task(task_id)
    log.info("Task %d cancelled and requeued.", task_id)
    return {"ok": True}


def _score_benchmark_task(task: dict, output: str, tokens_per_second: float | None) -> None:
    """Score a completed benchmark task and save scores to agent_scores."""
    assigned_to = task.get("assigned_to")
    if not assigned_to:
        return

    # The task details contain the benchmark ids to score
    details = task.get("details") or {}
    benchmark_ids: list[str] = details.get("benchmark_ids", [])
    if not benchmark_ids:
        # Try to derive from a single benchmark_id key
        bid = details.get("benchmark_id")
        if bid:
            benchmark_ids = [bid]

    if not benchmark_ids:
        return

    raw_scores: list[tuple[str, float, float]] = []
    for bid in benchmark_ids:
        benchmark = BENCHMARK_BY_ID.get(bid)
        if not benchmark:
            continue
        score, _details = score_response(benchmark, output, tokens_per_second)
        raw_scores.append((benchmark["dimension"], score, benchmark["max_score"]))

    if not raw_scores:
        return

    dim_scores = aggregate_dimension_scores(raw_scores)
    session_id = details.get("eval_session_id")

    for dim, score in dim_scores.items():
        db.save_agent_score(
            agent_id=assigned_to,
            eval_session_id=int(session_id or 0),
            dimension=dim,
            score=score,
            details={"task_id": task["id"], "benchmark_ids": benchmark_ids},
        )
