"""The downloaded project has the course layout: seven folders and plan.md, README.md, run.py in the root."""

import io
import json
import sqlite3
import zipfile

import pytest

import db
import output_pack

pytestmark = pytest.mark.unit

ROOT_ITEMS = {"backend", "database", "docs", "frontend", "integration", "review", "testing", "plan.md", "README.md", "run.py"}


def _task(key, kind, files=None, result="done text", title=None):
    return {"key": key, "type": kind, "title": title or key, "status": "done", "result": result, "files": json.dumps(files) if files else None, "performed_model": "m"}


def _app(tmp_path):
    db_file = tmp_path / "app.db"
    with sqlite3.connect(db_file) as conn:
        conn.execute("CREATE TABLE bugs (id INTEGER PRIMARY KEY, name TEXT)")
    return {"backend/main.py": b"app = 1", "backend/requirements.txt": b"fastapi\nuvicorn\n", "frontend/index.html": b"<html>", "database/app.db": db_file.read_bytes()}


def test_a_built_app_has_only_the_course_items_in_the_root(tmp_path):
    tasks = [_task("T1", "database", [{"path": "database/schema.sql", "content": "x"}]), _task("T2", "backend", [{"path": "backend/main.py", "content": "draft"}]),
             _task("T2-review", "review", result="looks fine", title="Backend review"), _task("T3", "integration", result="merged")]
    files = output_pack.pack({"name": "Bug app", "document": "the spec"}, tasks, _app(tmp_path), [{"kind": "agent_tests", "round": 1, "passed": 2, "failed": 0, "exit_code": 0}], "print('run')")
    assert {p.split("/")[0] for p in files} == ROOT_ITEMS
    assert files["backend/main.py"] == b"app = 1"                       # only the built app is in backend/
    assert files["docs/agent_drafts/backend/main.py"] == b"draft"        # the first draft is kept apart
    assert b"CREATE TABLE bugs" in files["database/schema.sql"]          # read from the saved database
    assert b"looks fine" in files["review/backend.md"]
    assert b"2 passed" in files["integration/report.md"] and b"merged" in files["integration/report.md"]
    assert b"python run.py" in files["README.md"] and b"fastapi" in files["README.md"]
    assert b"the spec" in files["docs/00-requirements.md"]


def test_without_a_built_app_the_task_files_still_land_in_the_folders():
    tasks = [_task("T1", "backend", [{"path": "main.py", "content": "code"}]), _task("T2", "documentation", result="how it works")]
    files = output_pack.pack({"name": "P", "document": ""}, tasks, {}, [], "run")
    assert "backend/T1/main.py" in files and "docs/T2.md" in files and "run.py" not in files and "plan.md" in files
    assert b"not built into a running app" in files["README.md"]


def test_the_download_is_a_zip_in_that_layout(client, tmp_path):
    project_id = db.create_project("Zip Layout", "doc", None)
    with db.connect() as conn:
        conn.execute("INSERT INTO tasks (project_id, key, stage, type, title, description, details, status, result, result_at) VALUES (?, 'T1', 1, 'backend', 'T', 'd', '{}', 'done', 'text', datetime('now'))", (project_id,))
    response = client.get(f"/api/projects/{project_id}/output.zip")
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert response.status_code == 200 and "plan.md" in names and "README.md" in names and all(n.split("/")[0] in ROOT_ITEMS for n in names)
