"""Project output download as a ZIP archive (PB-32).

When the project was built and opened in the web, the ZIP is the working app itself: its backend, its pages, its database
with the records entered so far, and calistir.py / calistir.bat that start it on any computer with Python. Every completed
task's files (or raw output) are added under ajan_ciktilari/. Without a built app only the task outputs are packaged.
"""

import io
import json
import re
import zipfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

import db
from prompt_loader import load_prompt

router = APIRouter(tags=["output"])


def _project_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"


_BAT = "@echo off\r\ncd /d %~dp0\r\npython calistir.py\r\npause\r\n"
_README = ("{name}\n\nÇalıştırmak için bilgisayarda Python 3.10 ya da üstü kurulu olmalı.\n"
           "Windows: calistir.bat dosyasına çift tıklayın.  Diğer sistemler: python calistir.py\n"
           "İlk açılışta gerekli paketler kurulur (internet gerekir), ardından tarayıcıda http://127.0.0.1:8080 açılır.\n"
           "Girilen kayıtlar data/app.db veritabanında saklanır; bu dosyayı paylaşırsanız kayıtlar da gider.\n"
           "Ajanların görev görev yazdığı ilk taslaklar ajan_ciktilari/ klasöründedir.\n")
_SKIP_PARTS = {"__pycache__", ".deps", ".history", ".git", "node_modules", "onceki"}  # onceki: databases of earlier builds
_SECRET_FILES = {"keys.json", ".env"}


def _app_files(project_id: int, name: str) -> dict[str, bytes]:
    """The built app as archive paths -> bytes; empty when the project has no built FastAPI app."""
    import workspace_builder as wb

    ws_dir = wb.safe_workspace_dir(f"proje-{project_id}")
    if not (ws_dir / "backend" / "main.py").is_file() or not (ws_dir / "ui").is_dir():
        return {}
    out: dict[str, bytes] = {}
    for folder, target in (("backend", "backend"), ("ui", "ui"), (".data", "data")):
        for file in (ws_dir / folder).rglob("*"):
            relative = file.relative_to(ws_dir / folder)
            if file.is_file() and not _SKIP_PARTS & set(relative.parts) and file.name not in _SECRET_FILES:
                out[f"{target}/{relative.as_posix()}"] = file.read_bytes()
    out.setdefault("backend/__init__.py", b"")
    requirements = ws_dir / "requirements.txt"
    out["requirements.txt"] = requirements.read_bytes() if requirements.is_file() else b"fastapi\nuvicorn\n"
    out["calistir.py"] = load_prompt("standalone_run.py.txt").encode("utf-8")
    out["calistir.bat"] = _BAT.encode("utf-8")
    out["BENIOKU.txt"] = _README.format(name=name).encode("utf-8")
    return out


def _task_files(tasks: list[dict]) -> dict[str, str]:
    out: dict[str, str] = {}
    for task in tasks:
        folder = f"{task['key']}_{task['type']}"
        try:
            files = json.loads(task["files"]) if task.get("files") else []
        except (json.JSONDecodeError, TypeError):
            files = []
        for f in files:
            out[f"{folder}/{f.get('path', 'output.txt').lstrip('/').replace('..', '')}"] = f.get("content", "")  # no path may leave the archive
        if not files and task.get("result"):
            out[f"{folder}/output.txt"] = task["result"]
    return out


@router.get("/api/projects/{project_id}/output.zip")
def download_output(project_id: int):
    """Download all completed task outputs for a project as a ZIP archive."""
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")

    tasks = [t for t in db.list_tasks(project_id) if t["status"] == "done" and t.get("result")]
    built = _app_files(project_id, project["name"])
    if not tasks and not built:
        raise HTTPException(status_code=404, detail="Henüz tamamlanmış görev yok.")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, data in built.items():
            zf.writestr(path, data)
        for path, text in _task_files(tasks).items():
            zf.writestr(f"ajan_ciktilari/{path}" if built else path, text)

    buf.seek(0)
    filename = f"{_project_slug(project['name'])}-{'uygulama' if built else 'output'}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/projects/{project_id}/output")
def get_output_summary(project_id: int):
    """Return a summary of completed task outputs (for the UI)."""
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")

    tasks = db.list_tasks(project_id)
    total = len([t for t in tasks if t["type"] != "requirements"])
    done = [t for t in tasks if t["status"] == "done" and t["type"] != "requirements"]
    in_progress = [t for t in tasks if t["assigned_to"] and t["status"] == "planned"]
    blocked = [t for t in tasks if t["status"] == "blocked"]

    return {
        "project_id": project_id,
        "project_name": project["name"],
        "tasks_total": total,
        "tasks_done": len(done),
        "tasks_in_progress": len(in_progress),
        "tasks_blocked": len(blocked),
        "has_output": len(done) > 0,
    }
