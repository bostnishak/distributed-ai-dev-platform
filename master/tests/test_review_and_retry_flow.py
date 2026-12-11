"""The review, retry and selection contract of the distributed task flow (audit findings 1, 2 and 4).

A review gets the real code and never goes to the code's author; its critical findings become fix tasks that are
reviewed again, at most twice; a failed task goes to another agent; a model whose window cannot hold the task is skipped.
"""

import json

import pytest

import db
import review_scheduler
import validation
from selection import select_agent

pytestmark = pytest.mark.integration

CODE = "```backend/main.py\nfrom fastapi import FastAPI\napp = FastAPI()\n\n@app.get('/api/kitaplar')\ndef liste():\n    return []\n```"


def _agent(client, auth_headers, agent_id, context_length=32768):
    payload = {"agent_id": agent_id, "member_name": agent_id, "model": "qwen2.5-coder:7b", "mode": "node",
               "context_length": context_length, "capabilities": ["completion"]}
    assert client.post("/api/agents/register", json=payload, headers=auth_headers).status_code == 200
    client.post(f"/api/agents/{agent_id}/heartbeat", json={"status": "idle"}, headers=auth_headers)


def _task(task_type="backend", key="T1", details=None):
    project_id = db.create_project("Akış", "belge", None)
    with db.connect() as conn:
        cursor = conn.execute(
            "INSERT INTO tasks (project_id, key, stage, type, title, description, details, status) VALUES (?, ?, 1, ?, ?, ?, ?, 'planned')",
            (project_id, key, task_type, "Kitap API", "Kitap uç noktaları", json.dumps(details or {})),
        )
        return project_id, cursor.lastrowid


def _done(client, auth_headers, task_id, agent_id, output):
    db.assign_task(task_id, agent_id, {"reason": "test"})
    return client.post(f"/api/tasks/{task_id}/result", json={"status": "done", "output": output}, headers=auth_headers).json()


def _review_of(project_id):
    return next(t for t in db.list_tasks(project_id) if t["type"] == "review")


def test_the_review_carries_the_real_code_and_skips_the_author(client, auth_headers):
    _agent(client, auth_headers, "yazar")
    project_id, task_id = _task()
    assert _done(client, auth_headers, task_id, "yazar", CODE)["validation"] == "ok"
    review = _review_of(project_id)
    assert "@app.get('/api/kitaplar')" in review["description"] and "backend/main.py" in review["description"]
    assert client.get("/api/agents/yazar/tasks/next", headers=auth_headers).status_code == 204  # the author is the only agent: it waits
    _agent(client, auth_headers, "inceleyen")
    got = client.get("/api/agents/inceleyen/tasks/next", headers=auth_headers)
    assert got.status_code == 200 and got.json()["id"] == review["id"]


def test_critical_findings_become_fix_tasks_that_are_reviewed_again(client, auth_headers):
    _agent(client, auth_headers, "yazar")
    _agent(client, auth_headers, "inceleyen")
    project_id, task_id = _task()
    _done(client, auth_headers, task_id, "yazar", CODE)
    review = _review_of(project_id)
    _done(client, auth_headers, review["id"], "inceleyen", "- KRİTİK: SQL sorgusu parametresiz kuruluyor\n- Biçim: değişken adları kısa")
    fixes = [t for t in db.list_tasks(project_id) if "-fix" in t["key"]]
    assert len(fixes) == 1 and fixes[0]["type"] == "backend" and "parametresiz" in fixes[0]["description"]
    assert "@app.get('/api/kitaplar')" in fixes[0]["description"]  # the fixer sees the code to fix
    _done(client, auth_headers, fixes[0]["id"], "yazar", CODE)
    assert any(t["key"] == f"{fixes[0]['key']}-review" for t in db.list_tasks(project_id))  # the fix is checked again


def test_fix_rounds_stop_after_two(client):
    review = {"id": 1, "project_id": db.create_project("Tur", "b", None), "key": "T1-review-fix1-review-fix1-review", "details": {}}
    assert review_scheduler.schedule_fix_tasks(review, ["KRİTİK hâlâ var"]) == []
    assert review_scheduler.critical_findings("1. **KRİTİK**: yetki denetimi yok\n- kritik: hata yakalanmıyor\n- not: isim") == ["yetki denetimi yok", "hata yakalanmıyor"]


def test_a_failed_task_goes_to_another_agent_when_there_is_one(client, auth_headers):
    _agent(client, auth_headers, "a1")
    _agent(client, auth_headers, "a2")
    _project_id, task_id = _task()
    db.assign_task(task_id, "a1", {"reason": "test"})
    client.post(f"/api/tasks/{task_id}/result", json={"status": "failed", "output": "HATA: model kapalı"}, headers=auth_headers)
    assert client.get("/api/agents/a1/tasks/next", headers=auth_headers).status_code == 204
    assert client.get("/api/agents/a2/tasks/next", headers=auth_headers).json()["id"] == task_id


def test_a_model_that_cannot_hold_the_task_is_not_chosen():
    from datetime import UTC, datetime

    now = datetime.now(UTC).isoformat()
    agents = [{"agent_id": "kucuk", "context_length": 2048, "last_seen_at": now}, {"agent_id": "buyuk", "context_length": 32768, "last_seen_at": now}]
    scores = {"kucuk": {"coding": 100}, "buyuk": {"coding": 10}}
    chosen, reason = select_agent("backend", 6000, agents, scores)
    assert chosen == "buyuk" and reason["skipped_for_context"] == ["kucuk"] and "sığıyor" in reason["summary"]
    assert select_agent("backend", 60000, agents, scores)[0] is None  # nobody can hold it: it waits, it is not forced


def test_the_task_context_is_estimated_from_what_the_agent_is_sent():
    import tasks_api

    small = tasks_api.context_tokens({"title": "x", "description": "y"})
    big = tasks_api.context_tokens({"title": "x", "description": "kod " * 5000})
    assert small > 0 and big > small + 4000


@pytest.mark.parametrize(("task_type", "output"), [
    ("backend", "Bu görev için FastAPI ile bir arka uç yazılmalı ve uç noktalar eklenmeli; açıklama uzun ama kod yok."),
    ("testing", "```python\nimport pytest\nx = 1\n```"),
    ("frontend", "Sayfada bir form ve tablo olacak, kullanıcı kayıt ekleyecek; ama HTML yok."),
    ("database", "Tablolar: kitaplar, üyeler. Sütunlar ve ilişkiler yazıldı ama şema yok."),
])
def test_long_text_without_the_types_output_fails(task_type, output):
    assert validation.validate_result(task_type, output)[0] is False


def test_performance_counts_each_task_once_and_does_not_invent_speed(client, auth_headers):
    _agent(client, auth_headers, "olcen")
    project_id, ok_id = _task()
    db.assign_task(ok_id, "olcen", {"reason": "test"})
    client.post(f"/api/tasks/{ok_id}/result", json={"status": "failed", "output": "HATA: kapalı"}, headers=auth_headers)
    db.assign_task(ok_id, "olcen", {"reason": "test"})
    client.post(f"/api/tasks/{ok_id}/result", json={"status": "done", "output": CODE, "generation_ms": 1200}, headers=auth_headers)
    stats = db.get_perf_stats(project_id)
    assert stats["status"]["done"] == 1 and stats["status"]["retried"] == 1 and stats["status"]["failed"] == 0
    assert stats["success_rate"] == 1.0  # the retried task is one task that finished, not one success and one failure
    assert stats["avg_tokens_per_second"] is None and not stats["tokens_per_second_measured"]  # no Ollama measure: no number
    row = next(r for r in stats["matrix"] if r["task_type"] == "backend")
    assert row["avg_generation_ms"] == 1200 and row["model"] == "qwen2.5-coder:7b"
    csv_text = client.get(f"/api/perf/stats.csv?project_id={project_id}").text
    assert "ölçülmedi" in csv_text and "olcen" in csv_text
