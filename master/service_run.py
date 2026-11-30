"""Builds and tests a generated HTTP service in Docker, whatever its language.

The service runs on an internal Docker network with no way out; a second, throw-away container runs the black-box
test against it. Compile errors, start errors and failed checks come back as text for the next repair.
"""

from __future__ import annotations

import json
import logging
import secrets
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

_log = logging.getLogger(__name__)
TEST_IMAGE = "python:3.12-slim"
_LIMITS = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--memory", "768m", "--cpus", "2", "--pids-limit", "256"]


@dataclass(frozen=True)
class Language:
    key: str
    image: str
    source: str  # the file the rules of the service live in
    build: str  # shell command run once; its failure is a compile error
    start: str


_TMP = "/tmp"  # noqa: S108, RUF100  # a folder inside the container
LANGUAGES = {
    "python": Language("python", "python:3.12-slim", "handler.py", "python -m py_compile server.py handler.py", "python server.py"),
    "node": Language("node", "node:22-slim", "handler.js", "node --check server.js && node --check handler.js", "node server.js"),
    "go": Language("go", "golang:1.23-alpine", "handler.go", f"GOCACHE={_TMP}/c go build -o {_TMP}/app server.go handler.go", f"{_TMP}/app"),
    "java": Language("java", "eclipse-temurin:21-jdk-alpine", "Handler.java", f"javac -d {_TMP}/classes Main.java Json.java Handler.java", f"java -cp {_TMP}/classes Main"),
    "rust": Language("rust", "rust:1-alpine", "main.rs", f"rustc --edition 2021 -O -o {_TMP}/app main.rs", f"{_TMP}/app"),
    "csharp": Language("csharp", "mcr.microsoft.com/dotnet/sdk:8.0-alpine", "Program.cs", f"dotnet build -nologo -v q -o {_TMP}/out", f"dotnet {_TMP}/out/app.dll"),
}
_ALIASES = (("csharp", r"c#|c ?sharp|\.net\b|asp\.net"), ("rust", r"\brust\b"), ("go", r"\bgo(?:lang)?\b"), ("java", r"\bjava\b(?!script)"), ("node", r"node(?:\.?js)?\b|javascript|express"), ("python", r"python|fastapi|flask|django"))


def language_of(request: str) -> str:
    import re

    low = request.lower()
    return next((key for key, pattern in _ALIASES if re.search(pattern, low)), "python")


def _docker(args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)  # noqa: S603, S607, RUF100  # fixed program, own arguments


def available(language: Language) -> bool:
    try:
        return all(_docker(["image", "inspect", image], 20).returncode == 0 for image in (language.image, TEST_IMAGE))
    except (OSError, subprocess.TimeoutExpired):
        return False


POSTGRES_IMAGE = "postgres:16-alpine"


def database_of(ws_dir: Path) -> str:
    """"postgres" when the workspace's service was written for it."""
    try:
        meta = json.loads((ws_dir / ".workspace_meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str((meta.get("service") or {}).get("database") or "")


def start_database(network: str, name: str) -> list[str]:
    """A PostgreSQL on the given network; the `docker run` options the service needs to reach it."""
    password = secrets.token_hex(12)
    started = _docker(["run", "-d", "--name", name, "--network", network, "--network-alias", "db", "--memory", "512m",
                       "-e", f"POSTGRES_PASSWORD={password}", "-e", "POSTGRES_DB=app", POSTGRES_IMAGE], 120)
    if started.returncode != 0:
        raise OSError(f"PostgreSQL açılamadı: {started.stderr[-300:]}")
    return ["-e", f"DATABASE_URL=postgresql://postgres:{password}@db:5432/app", "-e", "PYTHONPATH=/app/.deps"]


def install_driver(stage: Path) -> None:
    """psycopg, installed by a separate container that never sees the generated code run."""
    import workspace_docker

    deps = Path(tempfile.gettempdir()) / "cm6453_service_deps" / "psycopg"
    workspace_docker._pip_install(deps, ["psycopg[binary]"])
    if not (deps / ".ok").exists():
        raise OSError("psycopg kurulamadı (internet gerekir)")
    shutil.copytree(deps, stage / ".deps", dirs_exist_ok=True)


def verify(ws_dir: Path, language: Language, test_file: str = "test_api.py", port: int = 8080) -> tuple[bool, str]:
    """(every check passed, the report). The report starts with DERLEME/BAŞLATMA when the service never ran."""
    name = f"svc-{uuid.uuid4().hex[:10]}"
    database = database_of(ws_dir)
    with tempfile.TemporaryDirectory(prefix="cm6453_svc_") as tmp:
        stage = Path(tmp) / "ws"
        shutil.copytree(ws_dir, stage, ignore=shutil.ignore_patterns(".history", ".git", "node_modules", "data"))
        mount = ["-v", f"{stage.resolve()}:/app", "-w", "/app", "-e", f"PORT={port}", "-e", "WEBHOOK_SECRET=test-secret", "-e", f"HOME={_TMP}"]
        try:
            built = _docker(["run", "--rm", "--network", "none", *_LIMITS, *mount, language.image, "sh", "-c", language.build], 240)
            if built.returncode != 0:
                return False, "DERLEME HATASI:\n" + (built.stderr or built.stdout)[-2500:]
            _docker(["network", "create", "--internal", name], 60)
            extra: list[str] = []
            if database == "postgres":
                install_driver(stage)
                extra = start_database(name, f"{name}-db")
            started = _docker(["run", "-d", "--name", name, "--network", name, "--network-alias", "service", *_LIMITS, *mount, *extra, language.image,
                               "sh", "-c", f"{language.build} && {language.start}"], 120)
            if started.returncode != 0:
                return False, "BAŞLATMA HATASI:\n" + started.stderr[-2000:]
            tested = _docker(["run", "--rm", "--network", name, *_LIMITS, "-v", f"{stage.resolve()}:/app", "-w", "/app", "-e", "WEBHOOK_SECRET=test-secret",
                              TEST_IMAGE, "python", test_file, f"http://service:{port}"], 240)
            report = (tested.stdout + tested.stderr)[-4000:]
            if tested.returncode != 0:
                logs = _docker(["logs", "--tail", "40", name], 30)
                report += "\nSUNUCU GÜNLÜĞÜ:\n" + (logs.stdout + logs.stderr)[-1500:]
            return tested.returncode == 0, report
        except subprocess.TimeoutExpired:
            return False, "BAŞLATMA HATASI: süre aşıldı (sunucu yanıt vermiyor ya da derleme çok uzun)"
        except OSError as exc:
            _log.warning("docker çalıştırılamadı: %s", exc)
            return False, f"BAŞLATMA HATASI: {exc}"
        finally:
            for args in (["rm", "-f", "-v", name], ["rm", "-f", "-v", f"{name}-db"], ["network", "rm", name]):
                try:
                    _docker(args, 60)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    _log.warning("temizlik yapılamadı: %s", exc)


def score(report: str) -> int:
    """Passed checks; -1 when the service never ran, so that anything that runs is better."""
    import re

    found = re.search(r"SONUC (\d+)/(\d+)", report)
    return int(found.group(1)) if found else -1
