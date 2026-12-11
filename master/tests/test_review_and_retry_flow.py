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


def test_review_tasks_use_the_code_review_weights():
    from task_weights import WEIGHTS, get_weights

    assert get_weights("review") == WEIGHTS["code_review"] and get_weights("database") == WEIGHTS["database_schema"]


def test_only_the_assigned_agent_can_cancel_its_task(client, auth_headers):
    _agent(client, auth_headers, "sahip")
    _agent(client, auth_headers, "baska")
    _project_id, task_id = _task()
    db.assign_task(task_id, "sahip", {"reason": "test"})
    other = {**auth_headers, "X-Agent-Id": "baska"}
    assert client.post(f"/api/tasks/{task_id}/cancel", headers=other).status_code == 403
    assert client.post(f"/api/tasks/{task_id}/cancel", headers=auth_headers).status_code == 403  # an unnamed caller cannot either
    assert db.get_task(task_id)["assigned_to"] == "sahip"
    assert client.post(f"/api/tasks/{task_id}/cancel", headers={**auth_headers, "X-Agent-Id": "sahip"}).status_code == 200
    assert db.get_task(task_id)["assigned_to"] is None


def test_an_expired_lease_counts_as_a_try_and_leaves_the_silent_agent_out(client, auth_headers):
    _agent(client, auth_headers, "sessiz")
    _agent(client, auth_headers, "diger")
    _project_id, task_id = _task()
    for attempt in range(1, db.MAX_ATTEMPTS + 1):
        db.assign_task(task_id, "sessiz", {"reason": "test"}, lease_minutes=-1)
        assert db.expire_stale_leases() == 1
        task = db.get_task(task_id)
        assert task["attempt"] == attempt and task["details"]["failed_agents"] == ["sessiz"]
        if attempt == 1:
            assert client.get("/api/agents/sessiz/tasks/next", headers=auth_headers).status_code == 204  # the silent agent is skipped
    assert db.get_task(task_id)["status"] == "failed"  # it does not circle forever


def test_accepted_results_are_committed_to_the_shared_repository_under_the_agents_name(client, auth_headers):
    import shutil

    import project_repo

    if not shutil.which("git"):
        pytest.skip("git yok")
    _agent(client, auth_headers, "yazar-git")
    project_id, task_id = _task()
    db.assign_task(task_id, "yazar-git", {"reason": "test"})
    files = [{"path": "backend/main.py", "content": "from fastapi import FastAPI\napp = FastAPI()\n\n@app.get('/x')\ndef x():\n    return []\n"}]
    client.post(f"/api/tasks/{task_id}/result", json={"status": "done", "output": CODE, "files": files}, headers=auth_headers)
    log = project_repo.history(project_id)
    assert log[0]["agent"] == "yazar-git" and log[0]["files"] == ["backend/main.py"]
    assert client.get(f"/api/projects/{project_id}/repo").json()["commits"][0]["agent"] == "yazar-git"


def test_work_spreads_to_an_idle_agent_and_an_unexamined_agent_is_not_left_out():
    from datetime import UTC, datetime

    now = datetime.now(UTC).isoformat()
    agents = [{"agent_id": "dolu", "context_length": 32768, "last_seen_at": now, "open_tasks": 2},
              {"agent_id": "yeni", "context_length": 32768, "last_seen_at": now, "open_tasks": 0}]
    chosen, reason = select_agent("backend", 1000, agents, {"dolu": {"coding": 80, "reasoning": 80, "context": 80, "structured_output": 80}, "yeni": {}})
    assert chosen == "yeni" and "nötr 50" in reason["summary"]
    agents[0]["open_tasks"] = 0
    assert select_agent("backend", 1000, agents, {"dolu": {"coding": 80, "reasoning": 80, "context": 80, "structured_output": 80}, "yeni": {}})[0] == "dolu"


def test_stand_ins_share_their_load(client, monkeypatch):
    import local_standin
    import tasks_api

    monkeypatch.setattr(local_standin, "_running", {"uye1", "uye4"})
    monkeypatch.setattr(db, "open_task_counts", lambda: {"uye1": 1})
    loads = {a["agent_id"]: a["open_tasks"] for a in tasks_api._with_load([{"agent_id": "uye1"}, {"agent_id": "uye4"}, {"agent_id": "gercek"}])}
    assert loads == {"uye1": 1, "uye4": 1, "gercek": 0}  # uye4 waits behind uye1 on the same GPU


def test_a_task_does_not_wait_for_a_busy_stand_in_when_an_agent_is_idle():
    """Live run, 11 Dec: uye4 (77.5, one open task) kept T3 waiting while two connected agents were idle."""
    from datetime import UTC, datetime

    now = datetime.now(UTC).isoformat()
    agents = [{"agent_id": "uye4", "context_length": 131072, "last_seen_at": now, "open_tasks": 1},
              {"agent_id": "canli-a", "context_length": 32768, "last_seen_at": now, "open_tasks": 0}]
    strong = {"coding": 77.5, "reasoning": 77.5, "context": 77.5, "structured_output": 77.5, "speed": 77.5}
    assert select_agent("backend", 2500, agents, {"uye4": strong, "canli-a": {}})[0] == "canli-a"


def test_a_late_result_keeps_the_agent_that_did_the_work(client, auth_headers):
    """Live run, 11 Dec: a result that came after a restart cleared assigned_to was stored with no author."""
    _agent(client, auth_headers, "gec-ajan")
    project_id, task_id = _task()
    db.assign_task(task_id, "gec-ajan", {"reason": "test"})
    db.log_event("task_assigned", project_id=project_id, agent_id="gec-ajan", payload={"task_id": task_id})
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET assigned_to = NULL WHERE id = ?", (task_id,))
    client.post(f"/api/tasks/{task_id}/result", json={"status": "done", "output": CODE}, headers=auth_headers)
    assert db.get_task(task_id)["performed_by"] == "gec-ajan"


def test_all_findings_of_a_review_go_into_one_fix_task(client):
    """Live run, 11 Dec: three fix tasks per review (each reviewed again) grew two rounds into 9 fixes and 9 reviews."""
    review = {"id": 1, "project_id": db.create_project("Tek", "b", None), "key": "T4-review", "details": {}}
    made = review_scheduler.schedule_fix_tasks(review, ["- KRİTİK: a", "- KRİTİK: b", "- KRİTİK: c"])
    assert len(made) == 1
    fix = db.get_task(made[0])
    assert fix["key"] == "T4-review-fix" and all(x in fix["description"] for x in ("a", "b", "c"))
