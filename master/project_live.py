"""The put-together project started for real: its FastAPI backend in the closed Docker box and its pages in front of it.

The platform's run gate serves the pages at "/" and "/ui/..." and passes every other request to the backend, so a page
that calls /books reaches the agents' API. Only the packages the code imports from a short allow-list are installed.
"""

from __future__ import annotations

import asyncio
import re
import shutil
from pathlib import Path, PurePosixPath

_ALLOWED = {"fastapi", "uvicorn", "pydantic", "sqlalchemy", "python-multipart", "jinja2", "aiosqlite", "passlib", "bcrypt", "python-jose", "email-validator"}
_LOCAL_API_RE = re.compile(r"https?://(?:localhost|127\.0\.0\.1)(?::\d+)?")
_SERVER = '''"""Starts the agents' FastAPI backend; written by the platform."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".deps"), HERE]
import uvicorn  # noqa: E402

uvicorn.run("backend.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
'''


def has_backend(files: dict[str, str]) -> bool:
    return "FastAPI(" in files.get("backend/main.py", "")


def ui_files(files: dict[str, str], name: str) -> dict[str, str]:
    """The pages under the names the gate serves them; with more than one page, "/" lists them all."""
    import project_web

    pages = {p: t for p, t in files.items() if p.endswith((".html", ".css", ".js")) and p != "index.html" and not p.startswith("ui/")}
    out = {PurePosixPath(p).name: _LOCAL_API_RE.sub("", t) for p, t in pages.items() if not p.endswith(".html")}
    html = [p for p in pages if p.endswith(".html")]
    if len(html) == 1:
        return {**out, "index.html": _LOCAL_API_RE.sub("", pages[html[0]])}
    for path in html:
        base = PurePosixPath(path)
        out[f"{base.parent.name}-{base.name}" if base.name == "index.html" else base.name] = _LOCAL_API_RE.sub("", pages[path])
    return {**out, "index.html": project_web._index([f"/ui/{n}" for n in sorted(out) if n.endswith(".html")], name)}


def _ui(ws_dir: Path, files: dict[str, str], name: str) -> None:
    ui = ws_dir / "ui"
    shutil.rmtree(ui, ignore_errors=True)
    ui.mkdir()
    for file, text in ui_files(files, name).items():
        (ui / file).write_text(text, encoding="utf-8", newline="\n")


def _packages(ws_dir: Path) -> list[str]:
    import workspace_requirements

    return sorted({"fastapi", "uvicorn", *(p for p in workspace_requirements.declared_packages(ws_dir) if p in _ALLOWED)})


async def start(ws_dir: Path, files: dict[str, str], name: str, *, keep_ui: bool = False) -> dict[str, str]:
    """{"url"} of the running app; OSError or ValueError says why it could not be started."""
    import project_run
    import workspace_builder as wb
    import workspace_docker

    if not keep_ui:
        _ui(ws_dir, files, name)
    (ws_dir / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (ws_dir / "server.py").write_text(_SERVER, encoding="utf-8", newline="\n")
    await asyncio.to_thread(workspace_docker._pip_install, ws_dir / ".deps", _packages(ws_dir))
    if not (ws_dir / ".deps" / ".ok").is_file():
        raise OSError("Arka ucun paketleri (fastapi, uvicorn) kurulamadı.")
    meta = {**wb.load_workspace_meta(ws_dir), "web_database": True, "entry_point": "server.py"}
    wb.save_workspace_meta(ws_dir, meta)
    return await asyncio.to_thread(project_run.start, ws_dir, meta)
