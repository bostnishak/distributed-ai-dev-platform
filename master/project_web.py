"""The agents' outputs of a project, put together into one workspace and opened like the assistant's live preview.

Several agents often write the same file (four backend tasks each hand in backend/main.py). Python files with one path
are merged into one by the coder model, as an integration agent would, and the merge is kept only when it compiles;
SQL files are joined; pages with one name are kept side by side and linked from an index page.
"""

from __future__ import annotations

import asyncio
import html
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException

import api_paths
import db
import decompose
import project_integrate
import project_live
from prompt_loader import load_prompt

router = APIRouter(tags=["output"])
_CODE_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)


def _safe(path: str) -> str:
    parts = [p for p in PurePosixPath(str(path).replace("\\", "/")).parts if p not in ("", ".", "..", "/")]
    return "/".join(parts) or "output.txt"


def collected(project_id: int) -> dict[str, list[tuple[str, str]]]:
    """path -> [(task key, content)] of every finished task's files."""
    found: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for task in db.list_tasks(project_id):
        if task["status"] != "done" or not task.get("files"):
            continue
        try:
            files = json.loads(task["files"])
        except (json.JSONDecodeError, TypeError):
            continue
        for item in files:
            found[_safe(item.get("path", ""))].append((task["key"], str(item.get("content", ""))))
    return found


async def _merged_python(path: str, versions: list[tuple[str, str]]) -> tuple[str, bool]:
    import workspace_builder as wb

    model = await wb.pick_coder_model(None)
    parts = "\n\n".join(f"# --- {key} ---\n{text}" for key, text in versions)
    answer = await wb._ollama_generate(model, load_prompt("project_merge.txt"), f"Dosya: {path}\n\n{parts}", num_predict=8000, temperature=0.1)
    blocks = _CODE_RE.findall(answer)
    code = max(blocks, key=len) if blocks else ""
    try:
        compile(code, path, "exec")
    except SyntaxError:
        return versions[-1][1], False
    return code, bool(code.strip())


def _side_by_side(path: str, versions: list[tuple[str, str]]) -> dict[str, str]:
    pure = PurePosixPath(path)
    return {path: versions[0][1], **{str(pure.with_name(f"{pure.stem}-{key}{pure.suffix}")): text for key, text in versions[1:]}}


def _index(pages: list[str], name: str) -> str:
    links = "".join(f'<li><a href="{html.escape(p)}">{html.escape(p)}</a></li>' for p in pages)
    return (f'<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(name)}</title>'
            f'<style>body{{font-family:system-ui,sans-serif;max-width:720px;margin:40px auto;padding:0 16px}}a{{color:#0b7a75}}</style></head>'
            f"<body><h1>{html.escape(name)}</h1><p>Ajanların yazdığı sayfalar:</p><ul>{links}</ul></body></html>\n")


async def assemble(project_id: int) -> tuple[dict[str, str], list[str]]:
    """(files, notes) of the whole project."""
    files: dict[str, str] = {}
    notes: list[str] = []
    for path, versions in collected(project_id).items():
        if len(versions) == 1:
            files[path] = versions[0][1]
        elif path.endswith(".py"):
            files[path], merged = await _merged_python(path, versions)
            notes.append(f"{path}: {len(versions)} ajanın sürümü model tarafından birleştirildi." if merged else f"{path}: birleştirme derlenmedi; son sürüm kullanıldı.")
        elif path.endswith(".sql"):
            files[path] = "\n\n".join(f"-- {key}\n{text}" for key, text in versions)
        else:
            files.update(_side_by_side(path, versions))
            notes.append(f"{path}: {len(versions)} ajanın sürümü yan yana kondu.")
    return files, notes


def _workspace(project: dict[str, Any], files: dict[str, str]) -> Path:
    import workspace_builder as wb

    ws_id = f"proje-{project['id']}"
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    for path, text in files.items():
        (ws_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (ws_dir / path).write_text(text, encoding="utf-8", newline="\n")
    now = datetime.now(UTC).isoformat()
    wb.save_workspace_meta(ws_dir, {"id": ws_id, "name": project["name"], "project_type": "fullstack", "description": f"Proje #{project['id']} ajan çıktıları",
                                    "entry_point": "index.html", "requested_dirs": [], "model": "ajan-ekibi", "prompt": "", "created_at": now, "updated_at": now})
    return ws_dir


JOBS: dict[int, dict[str, Any]] = {}
_BARE_APP = "from fastapi import FastAPI\n\napp = FastAPI()\n"


def _spec(project: dict[str, Any]) -> dict[str, Any]:
    """The specification with its API paths made consistent, also for projects analysed before that was done."""
    raw = project.get("spec")
    try:
        spec = raw if isinstance(raw, dict) else json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    try:
        found = decompose.RequirementsSpec.model_validate(spec)
    except ValueError:
        return spec
    return {**spec, "api_endpoints": [e.model_dump() for e in api_paths.tidy(found.api_endpoints, found.entities)]}


async def _backend(job: dict[str, Any], ws_dir: Path, files: dict[str, str], project: dict[str, Any], spec: dict[str, Any]) -> str:
    """Start the backend and complete it against the specification; the running address."""
    started = await project_live.start(ws_dir, files, project["name"])
    for _round in range(project_integrate.REPAIRS):
        openapi = httpx.get(f"{started['url']}/openapi.json", timeout=15).json()
        gaps, faults = project_integrate.missing_endpoints(spec, openapi), await asyncio.to_thread(project_integrate.called, started["url"], spec)
        if not gaps and not faults:
            break
        job["stage"] = f"Entegrasyon ajanı arka ucu tamamlıyor ({len(gaps)} eksik uç, {len(faults)} hata)"
        if not await project_integrate.complete_backend(ws_dir, spec, gaps, faults):
            break
        files["backend/main.py"] = (ws_dir / "backend" / "main.py").read_text(encoding="utf-8")
        started = await project_live.start(ws_dir, files, project["name"])
    return started["url"]


async def _build(project_id: int) -> None:
    job = JOBS[project_id]
    project = db.get_project(project_id) or {}
    spec = _spec(project)
    job["stage"] = "Ajanların çıktıları birleştiriliyor"
    files, notes = await assemble(project_id)
    if spec.get("api_endpoints") and not project_live.has_backend(files):
        files["backend/main.py"] = _BARE_APP  # the agents wrote no backend; the integration agent writes it from the specification
    if not any(p.endswith(".html") for p in files) and not spec.get("pages"):
        raise ValueError("Henüz web sayfası üreten tamamlanmış görev yok.")
    files.setdefault("index.html", _index(sorted(p for p in files if p.endswith(".html")), project["name"]))
    ws_dir = _workspace(project, files)
    if not project_live.has_backend(files):
        job.update(url=f"/api/studio/workspaces/{ws_dir.name}/preview/index.html", notes=notes)
        return
    job["stage"] = "Arka uç kutuda başlatılıyor"
    url = await _backend(job, ws_dir, files, project, spec)
    if spec.get("pages"):
        drafts = {p: files[p] for p in files if p.endswith(".html") and p != "index.html"}
        written = await project_integrate.write_pages(ws_dir, spec, drafts, lambda line: job.update(stage=line))
        if written:
            (ws_dir / "ui" / "index.html").write_text(_index([f"/ui/{name}" for name in written], project["name"]), encoding="utf-8", newline="\n")
        job["stage"] = "Uygulama son haliyle başlatılıyor"
        url = (await project_live.start(ws_dir, files, project["name"], keep_ui=True))["url"]
    job["stage"] = "Uç noktalar ve sayfalar deneniyor"
    faults = await asyncio.to_thread(project_integrate.called, url, spec)
    notes.append("Şartnamedeki uç noktaların hepsi yanıt veriyor." if not faults else "Hâlâ sorunlu uç noktalar: " + "; ".join(faults[:8]))
    job.update(url=url, running=True, notes=[*notes, *await asyncio.to_thread(project_integrate.page_faults, url, ws_dir)])


async def _guarded(project_id: int) -> None:
    try:
        await _build(project_id)
    except (OSError, ValueError, httpx.HTTPError, RuntimeError) as exc:
        JOBS[project_id]["error"] = str(exc)[:400]
    finally:
        JOBS[project_id]["done"] = True


@router.post("/api/projects/{project_id}/web", status_code=202)
async def open_in_web(project_id: int, rebuild: bool = False) -> dict[str, Any]:
    """Starts the build; a build that is running, or one that finished well, is returned as it is unless a rebuild is asked for."""
    if not db.get_project(project_id):
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    known = JOBS.get(project_id)
    if known and (not known.get("done") or (not rebuild and known.get("url") and not known.get("error"))):
        return known
    JOBS[project_id] = {"stage": "Başlıyor", "done": False, "notes": []}
    asyncio.get_running_loop().create_task(_guarded(project_id))
    return JOBS[project_id]


@router.get("/api/projects/{project_id}/web")
def web_status(project_id: int) -> dict[str, Any]:
    if project_id not in JOBS:
        raise HTTPException(status_code=404, detail="Bu proje için web derlemesi başlatılmadı.")
    return JOBS[project_id]
