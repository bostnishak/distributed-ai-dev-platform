"""Boot a generated server for real, reachable on one local port, and restart it with its data kept.

The code runs in the hardened container (non-root, no capabilities, memory and process limits) on a copy of the
project; the only difference from the offline sandbox is that its port is published on 127.0.0.1.
"""

from __future__ import annotations

import contextlib
import re
import secrets
import shutil
import sqlite3
import tempfile
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import httpx

import atomic_io
import process_registry
import process_utils
import workspace_docker
import workspace_requirements
import workspace_smoke
from prompt_loader import load_prompt
from sandbox import runner

_READY_S = 60
_INSIDE = 8000
_INSERT_RE = re.compile(r'INSERT INTO "((?:[^"]|"")+)"')


def _docker(*args: str, timeout_s: int = 60) -> process_utils.ProcessResult:
    exe = shutil.which("docker")
    if not exe:
        raise OSError("docker bulunamadı")
    return process_utils.run_process([exe, *args], timeout_s=timeout_s)


def _gate(name: str, port: int, stage: Path) -> str:
    """The published port for a project opened to the network: it asks for an access code, the project itself is not published."""
    code = secrets.token_hex(4)
    forward = stage / ".forward.py"
    forward.write_text(load_prompt("run_forward.py.txt"), encoding="utf-8")
    address = _docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name).stdout.strip()
    bind = "0.0.0.0"  # noqa: S104, RUF100  # every address only when the user asks for it
    started = _docker("run", "-d", "--name", f"{name}-gate", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--memory", "256m", "-p", f"{bind}:{port}:8000",
                      "-e", f"ACCESS_CODE={code}", "-v", f"{forward.resolve()}:/forward.py:ro", "--user", runner.SANDBOX_UID_GID, runner.SANDBOX_IMAGE, "python", "/forward.py", address, str(_INSIDE), "8000")
    if not address or started.returncode != 0:
        raise OSError(f"ağ kapısı açılamadı: {started.stderr[-300:]}")
    return code


class LiveServer:
    def __init__(self, name: str, port: int, files: Path | None = None) -> None:
        self.name, self.port, self.files = name, port, files
        self.url = f"http://127.0.0.1:{port}"
        self.ready_s = 0.0
        self.code = ""  # the access code of a project opened to the network

    def rows(self) -> dict[str, int]:
        """{"file.table": rows} of every SQLite database the running copy has written."""
        counts: dict[str, int] = {}
        for path in sorted(self.files.rglob("*")) if self.files else []:
            if path.suffix not in (".db", ".sqlite", ".sqlite3") or ".deps" in path.parts:
                continue
            try:
                with contextlib.closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)) as conn:
                    counts.update({f"{path.name}.{table}": 0 for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")})
                    for line in conn.iterdump():  # one INSERT line per stored row
                        if inserted := _INSERT_RE.match(line):
                            counts[f"{path.name}.{inserted[1]}"] = counts.get(f"{path.name}.{inserted[1]}", 0) + 1
            except sqlite3.Error:
                continue
        return counts

    def logs(self) -> str:
        done = _docker("logs", "--tail", "30", self.name)
        return (done.stdout + done.stderr)[-1500:]

    def reason(self) -> str:
        """The line of the log that says what went wrong (the last error line, else the last line)."""
        lines = [line.strip() for line in self.logs().splitlines() if line.strip()]
        errors = [line for line in lines if "Error" in line or "Exception" in line]
        return (errors or lines or ["günlük boş"])[-1][:300]

    def alive(self) -> bool:
        return _docker("inspect", "-f", "{{.State.Running}}", self.name).stdout.strip() == "true"

    def wait(self) -> None:
        """Any answer below 500 on /health or / means the server is up (the gate's request for a code counts)."""
        deadline = time.time() + _READY_S
        while time.time() < deadline:
            for path in ("/health", "/"):
                try:
                    if httpx.get(self.url + path, timeout=2).status_code < 500:
                        return
                except httpx.HTTPError:
                    continue
            if _docker("inspect", "-f", "{{.State.Running}}", self.name).stdout.strip() == "false":
                raise OSError(f"sunucu açılırken durdu: {self.reason()}")
            time.sleep(0.5)
        raise OSError(f"sunucu {_READY_S} sn içinde yanıt vermedi: {self.reason()}")

    def restart(self) -> None:
        done = _docker("restart", "-t", "5", self.name)
        if done.returncode != 0:
            raise OSError(f"yeniden başlatılamadı: {done.stderr[-300:]}")
        self.wait()


def _command(ws_dir: Path, entry: Path) -> list[str]:
    module = entry.relative_to(ws_dir).with_suffix("").as_posix().replace("/", ".")
    source = entry.read_text(encoding="utf-8", errors="replace")
    if "FastAPI" in source:
        return ["python", "-m", "uvicorn", f"{module}:app", "--host", "0.0.0.0", "--port", str(_INSIDE)]
    if "Flask" in source:
        return ["python", "-m", "flask", "--app", module, "run", "--host", "0.0.0.0", "--port", str(_INSIDE)]
    raise ValueError("FastAPI ya da Flask giriş noktası bulunamadı")


@contextlib.contextmanager
def serve(ws_dir: Path, *, lan: bool = False) -> Iterator[LiveServer]:
    """The running server of a copy of the project; removed afterwards, the project itself is never written to.

    The port is on 127.0.0.1 unless the user asked to open the project to the local network.
    """
    entry = workspace_smoke._find_entry(ws_dir)
    if entry is None:
        raise ValueError("çalıştırılacak bir sunucu giriş noktası yok")
    command = _command(ws_dir, entry)
    packages = sorted({*workspace_requirements.declared_packages(ws_dir), "uvicorn", "fastapi"} if "uvicorn" in command else {*workspace_requirements.declared_packages(ws_dir), "flask"})
    port = process_registry.lease_port()
    name = f"cm6453-live-{uuid.uuid4().hex[:8]}"
    stage = Path(tempfile.mkdtemp(prefix="cm6453_live_"))
    try:
        workspace_docker._stage(ws_dir, packages, stage)
        published = ["-p", f"127.0.0.1:{port}:{_INSIDE}"]
        args = ["run", "-d", "--name", name, "--user", runner.SANDBOX_UID_GID, "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                "--memory", "512m", "--cpus", "1", "--pids-limit", "128", *([] if lan else published), "-v", f"{stage.resolve()}:/sandbox", "-w", "/sandbox",
                "-e", "PYTHONPATH=/sandbox/.deps:/sandbox", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp", runner.SANDBOX_IMAGE, *command]
        started = _docker(*args, timeout_s=120)
        if started.returncode != 0:
            raise OSError(f"kap açılamadı: {started.stderr[-300:]}")
        server = LiveServer(name, port, stage)
        if lan:
            server.code = _gate(name, port, stage)
        began = time.time()
        server.wait()
        server.ready_s = round(time.time() - began, 1)
        yield server
    finally:
        _docker("rm", "-f", name, f"{name}-gate")
        process_registry.release_port(port)
        with contextlib.suppress(OSError):
            atomic_io.remove_tree(stage)
