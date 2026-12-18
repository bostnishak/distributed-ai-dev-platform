"""The layout of the downloaded project (the form the course asks for): backend/, database/, docs/, frontend/, integration/,
review/, testing/ and plan.md, README.md, run.py in the root. Built here from the project's tasks, its built app and the
checks that were run on it; nothing is invented: a folder without material says so."""

import json
import re
import sqlite3

_FOLDER = {"documentation": "docs", "requirements": "docs"}
_FOLDERS = ("backend", "database", "docs", "frontend", "integration", "review", "testing")
_PAGE_DIR = {"ui": "frontend", ".data": "database"}


def task_files(task: dict) -> dict[str, str]:
    """The files one task wrote, as paths relative to the project root; a result without files becomes a .md note."""
    try:
        files = json.loads(task["files"]) if task.get("files") else []
    except (json.JSONDecodeError, TypeError):
        files = []
    folder = _FOLDER.get(task["type"], task["type"])
    out: dict[str, str] = {}
    for f in files:
        path = str(f.get("path", "output.txt")).lstrip("/").replace("..", "")
        out[path if path.split("/")[0] in _FOLDERS else f"{folder}/{task['key']}/{path}"] = f.get("content", "")
    if not files and task.get("result"):
        out[f"{folder}/{task['key']}.md"] = task["result"]
    return out


def plan(name: str, tasks: list[dict]) -> str:
    rows = "\n".join(f"| {t['key']} | {t['type']} | {t['title']} | {t['status']} | {t.get('performed_model') or ''} |" for t in tasks)
    return f"# {name} - build plan\n\nThe master agent split the requirement into these tasks; agents running local models did them.\n\n| Task | Type | Title | Status | Model |\n|---|---|---|---|---|\n{rows}\n"


def schema_of(db_bytes: bytes) -> str:
    """The CREATE statements of a SQLite file (read from the file's own bytes)."""
    conn = sqlite3.connect(":memory:")
    try:
        conn.deserialize(db_bytes)
        rows = [r[0] for r in conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'")]
    except sqlite3.Error:
        return ""
    finally:
        conn.close()
    return ";\n\n".join(rows) + ";\n" if rows else ""


def _base_key(key: str) -> str:
    return re.sub(r"(-review)+(-fix)*$", "", key)


def reviews(tasks: list[dict]) -> dict[str, str]:
    """review/<type>.md: the review notes, grouped by the type of the task they looked at."""
    types = {t["key"]: t["type"] for t in tasks}
    grouped: dict[str, list[str]] = {}
    for t in tasks:
        if t["type"] == "review" and t.get("result"):
            grouped.setdefault(types.get(_base_key(t["key"]), "general"), []).append(f"## {t['title']}\n\n{t['result']}\n")
    return {f"review/{kind}.md": f"# Review: {kind}\n\n" + "\n".join(parts) for kind, parts in grouped.items()}


def checks_report(checks: list[dict]) -> str:
    if not checks:
        return "No automated checks were recorded for this project."
    return "\n".join(f"- {c['kind']} (round {c['round']}): {c['passed']} passed, {c['failed']} failed, exit code {c['exit_code']}" for c in checks)


def pack(project: dict, tasks: list[dict], app: dict[str, bytes], checks: list[dict], run_py: str) -> dict[str, bytes]:
    """Every file of the downloaded project: path -> bytes."""
    out: dict[str, bytes] = {}
    done = [t for t in tasks if t["status"] == "done" and t.get("result")]
    for task in done:
        if task["type"] != "review":
            for path, text in task_files(task).items():
                out[f"docs/agent_drafts/{path}" if app else path] = text.encode("utf-8")  # next to a built app the first drafts stay out of its folders
    for path, data in app.items():  # the built app wins over the first drafts
        out[path] = data
    for path, text in reviews(done).items():
        out[path] = text.encode("utf-8")
    name = project["name"]
    db_file = out.get("database/app.db")
    schema = schema_of(db_file) if db_file else ""
    if schema:
        out["database/schema.sql"] = ("-- read from database/app.db (the tables the app uses)\n" + schema).encode("utf-8")
    out["docs/00-requirements.md"] = f"# Requirement: {name}\n\n{project.get('document') or ''}\n".encode()
    listing = {d: sorted(p for p in out if p.startswith(d + "/")) for d in ("backend", "database", "frontend", "testing")}
    for number, (folder, files) in enumerate(listing.items(), start=1):
        out[f"docs/{number:02d}-{folder}.md"] = (f"# {folder.capitalize()}\n\n" + ("\n".join(f"- `{f}`" for f in files) or "No file was produced for this part.") + "\n").encode("utf-8")
    if not listing["testing"]:
        out["testing/README.md"] = b"The agents wrote no runnable test files for this build. The checks that were run are listed in integration/report.md.\n"
    integration = [t["result"] for t in done if t["type"] == "integration"]
    out["integration/report.md"] = (f"# Integration report: {name}\n\nStart the project with `python run.py`.\n\n## Checks that were run\n\n{checks_report(checks)}\n\n" + "\n\n".join(integration) + "\n").encode("utf-8")
    out["plan.md"] = plan(name, tasks).encode("utf-8")
    requirements = out.get("backend/requirements.txt", b"").decode("utf-8", "replace").split()
    out["README.md"] = readme(name, bool(app), requirements).encode("utf-8")
    if app:
        out["run.py"] = run_py.encode("utf-8")
    return out


def readme(name: str, built: bool, requirements: list[str]) -> str:
    body = f"# {name}\n\nBuilt by the CM6453 distributed agent platform: the master agent split the requirement into tasks (plan.md) and agents running local models did them.\n\n## Folders\n`backend/` API code, `frontend/` pages, `database/` the SQLite file with the saved records and its schema, `docs/` notes, `review/` review notes, `testing/` tests, `integration/` integration report.\n\n"
    if built:
        packages = ", ".join(requirements) if requirements else "see backend/requirements.txt"
        return body + f"## Run\n```\npython run.py\n```\nNeeds Python 3.10+. The first start installs the packages in backend/requirements.txt ({packages}; internet needed), then the app opens at http://127.0.0.1:8080 . The records are kept in `database/app.db`.\n"
    return body + "## Run\nThis project was not built into a running app; the agents' files are in the folders above.\n"
