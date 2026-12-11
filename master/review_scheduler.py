"""Automatic review task creation after code tasks complete (PB-42, PB-43).

After a backend/frontend/database_schema/integration task is marked done,
this module creates:
  1. A sibling "review" task (reviewer != original author — PB-43).
  2. If a review task finds critical issues, a "fix" task is created (PB-42).

This is called by tasks_api after validation passes.
"""
from __future__ import annotations

import json
import logging
import re

import db

log = logging.getLogger(__name__)

# Task types that should automatically get a review sibling
_REVIEWABLE_TYPES = {"backend", "frontend", "database_schema", "integration"}

# Task types that should automatically get a testing sibling
_TESTABLE_TYPES = {"backend", "frontend", "integration"}


_CODE_LIMIT = 6000  # characters of code put in front of the reviewer
MAX_FIX_ROUNDS = 2  # PB-42: review -> fix -> review at most twice; what remains is shown, not looped on


def code_to_review(task: dict) -> str:
    """The task's real code: its files when the master extracted them (path headers), else the result text it sent."""
    files = task.get("files")
    try:
        files = json.loads(files) if isinstance(files, str) else files
    except (TypeError, ValueError):
        files = None
    if files:
        text = "\n\n".join(f"--- {f.get('path', '?')} ---\n{f.get('content', '')}" for f in files)
    else:
        text = (task.get("result") or task.get("output") or "").strip()
    return text[:_CODE_LIMIT] + ("…" if len(text) > _CODE_LIMIT else "")


_CRITICAL = re.compile(r"^\s*(?:[-*]|\d+[.)])?\s*\**\s*(?:KR[İI]T[İI]K|CRITICAL|Kritik)\s*\**\s*[:-]\s*(.+)$", re.IGNORECASE | re.MULTILINE)


def critical_findings(review_output: str) -> list[str]:
    """The lines the reviewer marked critical ('- KRİTİK: ...')."""
    return [m.group(1).strip() for m in _CRITICAL.finditer(review_output or "") if m.group(1).strip()]


def schedule_review(completed_task: dict) -> int | None:
    """Create a review task for a completed code task.

    Returns the new task id, or None if no review was scheduled.
    """
    task_type = completed_task.get("type", "")
    if task_type not in _REVIEWABLE_TYPES:
        return None

    project_id = completed_task.get("project_id")
    performed_by = completed_task.get("performed_by")
    task_key = completed_task.get("key", "?")

    if not project_id:
        return None

    title = f"{completed_task.get('title', task_key)} — kod incelemesi"
    description = (
        f"T{completed_task.get('id', '?')} görevinin çıktısını incele. "
        "Her kritik bulguyu '- KRİTİK: ...' satırıyla yaz; bunlar düzeltme görevi olur.\n\n"
        f"=== İncelenecek Kod ===\n{code_to_review(completed_task)}"
    )
    # depends_on the completed task
    depends_on = [task_key] if task_key else []

    new_id = db.create_task(
        project_id=project_id,
        key=f"{task_key}-review",
        title=title,
        description=description,
        task_type="review",
        depends_on=depends_on,
        details={"reviewed_task_id": completed_task.get("id"), "exclude_agent_id": performed_by},
    )
    log.info(
        "Created review task %d for completed task %d (project %d, exclude agent %s).",
        new_id, completed_task.get("id", -1), project_id, performed_by,
    )
    return new_id


def schedule_fix_tasks(review_task: dict, findings: list[str]) -> list[int]:
    """Create fix tasks from critical review findings (PB-42).

    Args:
        review_task: the completed review task dict.
        findings: list of critical finding strings from the review output.

    Returns:
        list of newly created fix task ids.
    """
    project_id = review_task.get("project_id")
    review_key = review_task.get("key", "?")
    if not project_id or not findings:
        return []
    if review_key.count("-fix") >= MAX_FIX_ROUNDS:  # the last round: what is still wrong is reported, not fixed again
        db.log_event("review_findings_left", project_id=project_id, payload={"review_task_id": review_task.get("id"), "findings": findings[:10]})
        return []
    reviewed = db.get_task(int((review_task.get("details") or {}).get("reviewed_task_id") or 0)) or {}
    fix_type = reviewed.get("type") if reviewed.get("type") in _REVIEWABLE_TYPES else "backend"
    code = code_to_review(reviewed) if reviewed else ""

    # one fix task for all findings of the review: separate tasks rewrote the same file one after another and each got its
    # own review, so two rounds grew to 9 fixes and 9 reviews on a single graphics card
    listed = "\n".join(f"- {finding}" for finding in findings[:5])
    fix_id = db.create_task(
        project_id=project_id,
        key=f"{review_key}-fix",
        title=f"Düzeltme: {findings[0][:60]}",
        description=f"İnceleme bulguları:\n{listed}\n\nBu bulguların hepsini düzelt ve dosyanın tamamını yaz.\n\n=== Mevcut Kod ===\n{code}",
        task_type=fix_type,
        depends_on=[review_key],
        details={"findings": findings[:5], "source_review_task_id": review_task.get("id"), "fixes_task_id": reviewed.get("id")},
    )
    new_ids = [fix_id]
    log.info("Created fix task %d from review %d (%d findings).", fix_id, review_task.get("id", -1), len(findings[:5]))
    return new_ids
