"""PB-32: the shared project repository. Each project has its own git repository; every accepted task result is
committed there under the name of the agent that wrote it, so the history shows who wrote which file and when.

The repository lives next to the database (data/repos/project-<id>); it is plain git, so it can be cloned or pushed.
A file two agents both wrote keeps both versions in the history, the later commit on top; the build's merge decides the
final content.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path, PurePosixPath

import config

log = logging.getLogger("project_repo")
_GIT = shutil.which("git")
_TIMEOUT_S = 30
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def repo_dir(project_id: int) -> Path:
    return config.DATA_DIR / "repos" / f"project-{project_id}"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([_GIT or "git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",  # noqa: S603, RUF100
                          errors="replace", timeout=_TIMEOUT_S, check=False)


def _safe_path(path: str) -> PurePosixPath | None:
    clean = PurePosixPath(path.replace("\\", "/").lstrip("/"))
    if not clean.parts or ".." in clean.parts or clean.parts[0] == ".git":
        return None
    return clean


def _ensure(repo: Path, project_name: str) -> None:
    if (repo / ".git").is_dir():
        return
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "README.md").write_text(f"# {project_name}\n\nAjanların ortak proje deposu (PB-32). Her commit, dosyayı yazan ajanın adıyla atılır.\n",
                                    encoding="utf-8", newline="\n")
    _git(repo, "add", "README.md")
    _git(repo, "-c", "user.name=master", "-c", "user.email=master@team6.local", "commit", "-q", "-m", "Proje deposu açıldı")


def commit_task(project_id: int, project_name: str, task: dict, files: list[dict]) -> str | None:
    """Write the task's files and commit them as the agent that wrote them. The commit id, or None (no git, nothing new)."""
    if not _GIT or not files:
        return None
    repo = repo_dir(project_id)
    _ensure(repo, project_name)
    written = []
    for item in files:
        rel = _safe_path(str(item.get("path", "")))
        if rel is None:
            continue
        target = repo / Path(*rel.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(item.get("content", "")), encoding="utf-8", newline="\n")
        written.append(rel.as_posix())
    if not written:
        return None
    _git(repo, "add", "--", *written)
    if not _git(repo, "diff", "--cached", "--quiet").returncode:
        return None  # the same content again: nothing to commit
    agent = str(task.get("assigned_to") or task.get("performed_by") or "ajan")
    author = f"{agent} <{_SAFE_NAME.sub('-', agent)}@team6.local>"
    message = f"{task.get('key', '')} {task.get('title', '')} ({task.get('type', '')})".strip()
    done = _git(repo, "-c", "user.name=master", "-c", "user.email=master@team6.local", "commit", "-q", f"--author={author}", "-m", message)
    if done.returncode:
        log.warning("project %s commit failed: %s", project_id, done.stderr.strip()[:200])
        return None
    return _git(repo, "rev-parse", "--short", "HEAD").stdout.strip() or None


def history(project_id: int, limit: int = 200) -> list[dict]:
    """The repository's commits, newest first: id, author (the agent), date, message and the files it touched."""
    repo = repo_dir(project_id)
    if not _GIT or not (repo / ".git").is_dir():
        return []
    out = _git(repo, "log", f"-{limit}", "--name-only", "--format=\x1e%h\x1f%an\x1f%aI\x1f%s").stdout
    commits = []
    for block in out.split("\x1e"):
        if not block.strip():
            continue
        head, *names = block.strip("\n").split("\n")
        sha, author, date, subject = [*head.split("\x1f"), "", "", "", ""][:4]
        commits.append({"id": sha, "agent": author, "date": date, "message": subject, "files": [n for n in names if n.strip()]})
    return commits
