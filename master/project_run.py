"""Brings the conversation's project up and hands out its address.

The project runs in a container on a network with no way out. A second, tiny container of the platform's own publishes
one port: on 127.0.0.1, or on every address when the user asks to open it to the local network. Data written to /data
is kept in the project's .data folder, so it survives a stop.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import shutil
import socket
import tempfile
import time
from pathlib import Path

import httpx

import process_registry
import process_utils
import secret_rules
import service_database
import service_run
from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
_LABEL = "cm6453.run"
_INSIDE = 8080
_READY_S = 180  # compiled languages build while starting
_WEB_IMAGE = "python:3.12-slim"
_LIMITS = [*process_utils.container_user(), "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--memory", "768m", "--cpus", "2", "--pids-limit", "256", "--restart", "no"]
_SKIP = (".history", ".git", "data", ".data", "node_modules", "dist")


def _docker(*args: str, timeout_s: float = 60) -> process_utils.ProcessResult:
    exe = shutil.which("docker")
    if not exe:
        raise OSError("Docker kurulu değil: https://www.docker.com/products/docker-desktop/")
    return process_utils.run_process([exe, *args], timeout_s=timeout_s)


def docker_ready() -> bool:
    try:
        return _docker("info", "--format", "{{.ServerVersion}}", timeout_s=20).returncode == 0
    except OSError:
        return False


def _names(ws_id: str) -> dict[str, str]:
    base = f"cm6453-run-{ws_id.lower()}"
    return {"app": base, "gate": f"{base}-gate", "db": f"{base}-db", "net": f"{base}-net", "volume": f"{base}-data"}


def _need_docker() -> None:
    import machine

    if not machine.ensure_docker():
        raise OSError("Docker açılamadı (kurulu değil ya da hazır olmadı). Docker Desktop'ı kendin açıp tekrar dene.")


def lan_address() -> str:
    """The address of this computer on the local network ("" when there is none)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))  # no packet is sent; the system only picks the interface
            address = probe.getsockname()[0]
        except OSError:
            return ""
    return "" if address.startswith("127.") else address


def tailnet_address() -> str:
    """This computer's Tailscale address ("" without Tailscale): the apps are also published there, so every member on the
    tailnet can open and use them while the local network still cannot reach them."""
    import subprocess

    tool = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
    try:
        said = subprocess.run([tool, "ip", "-4"], capture_output=True, text=True, timeout=5, check=False)  # noqa: S603, RUF100  fixed tool, fixed arguments
    except (OSError, subprocess.SubprocessError):
        return ""
    address = said.stdout.strip().splitlines()[0] if said.returncode == 0 and said.stdout.strip() else ""
    return address if address.startswith("100.") else ""


def plan(ws_dir: Path, meta: dict) -> tuple[str, str, str]:
    """(kind, image, command) for the project; ValueError when there is nothing that can be served."""
    if service := meta.get("service"):
        language = service_run.LANGUAGES[service["language"]]
        return "service", language.image, f"{language.build} && {language.start}"
    if meta.get("web_database") and (ws_dir / "server.py").is_file():
        return "web", _WEB_IMAGE, "python server.py"
    for folder in ("", "public", "frontend"):
        if (ws_dir / folder / "index.html").is_file():
            return "static", _WEB_IMAGE, f"python -m http.server {_INSIDE} --directory /app/{folder}"
    raise ValueError("Bu projede açılacak bir web sayfası ya da servis yok. Komut satırı programlarını `terminalde: python main.py` ile deneyebilirsin.")


def service_keys(ws_dir: Path) -> dict[str, str]:
    """The payment key and the webhook secret of this project: made once, kept with its data, never in the code."""
    stored = ws_dir / ".data" / "keys.json"
    if not stored.is_file():
        stored.parent.mkdir(exist_ok=True)
        stored.write_text(json.dumps({"PAYMENT_API_KEY": secrets.token_hex(24), "WEBHOOK_SECRET": secrets.token_hex(24)}), encoding="utf-8")
    return json.loads(stored.read_text(encoding="utf-8"))


def _database(ws_dir: Path, names: dict[str, str], kind: str) -> list[str]:
    secret = ws_dir / ".data" / f"{kind}_password"
    if not secret.is_file():
        secret.write_text(secrets.token_hex(12), encoding="utf-8")
    password = secret.read_text(encoding="utf-8").strip()
    server = service_database.SERVERS[kind]
    started = _docker("run", "-d", "--name", names["db"], "--label", f"{_LABEL}={ws_dir.name}", "--network", names["net"], "--network-alias", "db",
                      "--memory", "768m", "-v", f"{names['volume']}-{kind}:{server.folder}", *service_database.server_options(kind, password),
                      server.image, timeout_s=240)
    if started.returncode != 0:
        raise OSError(f"{server.label} açılamadı: {started.stderr[-300:]}")
    service_database.wait_ready(names["db"], kind)
    return service_database.app_options(kind, password)


def database_container(ws_id: str) -> str:
    return _names(ws_id)["db"]


def _private(ws_dir: Path) -> set[str]:
    """Files a web server must never hand out: hidden ones, secret ones and those with a secret inside."""
    hidden = {p.relative_to(ws_dir).as_posix() for p in secret_rules.project_files(ws_dir) if p.name.startswith(".") or p.name in ("Dockerfile", "docker-compose.yml")}
    return hidden | {name for name, _ in secret_rules.findings(ws_dir)}


def _stage(ws_dir: Path, database: str, *, web: bool = False) -> Path:
    stage = Path(tempfile.gettempdir()) / "cm6453_run" / ws_dir.name
    shutil.rmtree(stage, ignore_errors=True)
    shutil.copytree(ws_dir, stage, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*_SKIP))
    if web:  # a page's files are all reachable by anyone who can open it
        for name in _private(ws_dir):
            (stage / name).unlink(missing_ok=True)
    if database:
        service_database.install_driver(stage, database)
    return stage


def _wait(url: str, names: dict[str, str], code: str = "") -> None:
    deadline = time.time() + _READY_S
    while time.time() < deadline:
        try:
            if httpx.get(f"{url}/health", headers={"X-Access-Code": code} if code else None, timeout=4).status_code < 500:
                return
        except httpx.HTTPError:
            pass
        if _docker("inspect", "-f", "{{.State.Running}}", names["app"]).stdout.strip() == "false":
            break
        time.sleep(0.7)
    log = _docker("logs", "--tail", "40", names["app"])
    raise OSError("Proje açılırken durdu ya da yanıt vermedi:\n" + (log.stdout + log.stderr)[-1800:])


def start(ws_dir: Path, meta: dict, *, lan: bool = False) -> dict[str, str]:
    """{"url", "lan_url", "kind"}; OSError or ValueError says why it could not be opened."""
    _need_docker()
    kind, image, command = plan(ws_dir, meta)
    database = str((meta.get("service") or {}).get("database") or meta.get("database") or "")
    stop(ws_dir.name)
    names = _names(ws_dir.name)
    label = f"{_LABEL}={ws_dir.name}"
    (ws_dir / ".data").mkdir(exist_ok=True)
    stage = _stage(ws_dir, database, web=kind in ("static", "web"))
    interface = stage / "ui" if (stage / "ui" / "index.html").is_file() else None
    forward = stage / ".forward.py"
    forward.write_text(load_prompt("run_forward.py.txt"), encoding="utf-8")
    port = process_registry.lease_port()
    make_room(ws_dir.name)
    try:
        if _docker("network", "create", "--internal", "--label", label, names["net"]).returncode != 0:
            raise OSError("Docker ağı kurulamadı")
        extra = _database(ws_dir, names, database) if database else []
        extra += [arg for name, value in service_keys(ws_dir).items() for arg in ("-e", f"{name}={value}")]
        ollama = f"/__ollama_{secrets.token_hex(8)}" if meta.get("ollama") else ""
        extra += ["-e", f"OLLAMA_URL=http://{names['gate']}:8000{ollama}", "-e", f"OLLAMA_MODEL={meta['ollama']}"] if ollama else []
        app = _docker("run", "-d", "--name", names["app"], "--label", label, "--network", names["net"], "--network-alias", "app", *_LIMITS,
                      "-v", f"{stage.resolve()}:/app", "-v", f"{(ws_dir / '.data').resolve()}:/data", "-w", "/app", "-e", f"PORT={_INSIDE}",
                      "-e", "DATA_DIR=/data", "-e", "HOME=/tmp", *extra, image, "sh", "-c", command, timeout_s=180)
        if app.returncode != 0:
            raise OSError(f"Kap açılamadı (imaj yoksa: docker pull {image}): {app.stderr[-300:]}")
        bind = "0.0.0.0" if lan else "127.0.0.1"  # noqa: S104, RUF100  # every address only when the user asks for it
        code = secrets.token_hex(4) if lan else ""
        tailnet = "" if lan or os.environ.get("RUN_ON_TAILNET", "on") != "on" else tailnet_address()
        shared = ["-p", f"{tailnet}:{port}:8000"] if tailnet else []
        gate = _docker("run", "-d", "--name", names["gate"], "--label", label, "--label", f"cm6453.port={port}", "-p", f"{bind}:{port}:8000", *shared, *_LIMITS, "-e", f"ACCESS_CODE={code}", "-e", f"OLLAMA_PATH={ollama}", "-e", f"STRIP_API={int(kind == 'service')}",
                       "-v", f"{forward.resolve()}:/forward.py:ro", *(["-v", f"{interface.resolve()}:/ui:ro"] if interface else []), _WEB_IMAGE,
                       "python", "/forward.py", "app", str(_INSIDE), "8000", *(["/ui"] if interface else []), timeout_s=120)
        if gate.returncode != 0 or _docker("network", "connect", names["net"], names["gate"]).returncode != 0:
            raise OSError(f"Port açılamadı: {gate.stderr[-300:]}")
        url = f"http://127.0.0.1:{port}"
        _wait_for(url, names, kind, code)
    except (OSError, ValueError):
        stop(ws_dir.name)
        raise
    address = lan_address() if lan else ""
    return {"url": url, "lan_url": f"http://{address}:{port}" if address else "", "tailnet_url": f"http://{tailnet}:{port}" if tailnet else "", "kind": kind, "code": code}


def _wait_for(url: str, names: dict[str, str], kind: str, code: str = "") -> None:
    if kind != "static":
        _wait(url, names, code)
        return
    deadline = time.time() + 40
    while time.time() < deadline:
        try:
            httpx.get(url, headers={"X-Access-Code": code} if code else None, timeout=4)
            return
        except httpx.HTTPError:
            time.sleep(0.5)
    raise OSError("Sayfa sunucusu yanıt vermedi")


def _labelled(ws_id: str, what: str) -> list[str]:
    filters = ["--filter", f"label={_LABEL}={ws_id}" if ws_id else f"label={_LABEL}"]
    command = ["ps", "-aq", *filters] if what == "ps" else ["network", "ls", "-q", *filters]
    return _docker(*command).stdout.split()


MAX_OPEN = int(os.environ.get("PROJECT_MAX_OPEN", "3"))  # each open project keeps two containers and a network; older ones close and start again when opened


def make_room(keep: str) -> list[str]:
    """Close the projects opened longest ago so at most MAX_OPEN - 1 stay open besides the one starting; their data stays and
    they start again when opened. Networks left without containers are removed too. The projects closed."""
    rows = []
    for net in _labelled("", "network"):
        shown = _docker("network", "inspect", "-f", f'{{{{.Created}}}}|{{{{index .Labels "{_LABEL}"}}}}|{{{{len .Containers}}}}', net).stdout.strip()
        if shown.count("|") == 2:
            created, ws_id, used = shown.split("|")
            rows.append((created, ws_id, used != "0"))
    closed = []
    for _, ws_id, used in sorted(rows):
        if ws_id != keep and (not used or len(rows) - len(closed) >= MAX_OPEN):
            stop(ws_id)
            closed.append(ws_id)
    return [ws_id for _, ws_id, used in sorted(rows) if used and ws_id in closed]


def stop(ws_id: str) -> bool:
    """Remove the project's containers and network; the data stays."""
    found = _labelled(ws_id, "ps")
    if found:
        _docker("rm", "-f", "-v", *found, timeout_s=120)
    if networks := _labelled(ws_id, "network"):
        _docker("network", "rm", *networks)
    return bool(found)


def forget_data(ws_id: str) -> None:
    """The project's database server data goes too (the trial records of the checks)."""
    stop(ws_id)
    for kind in service_database.SERVERS:
        _docker("volume", "rm", f"{_names(ws_id)['volume']}-{kind}")


def running() -> list[tuple[str, str]]:
    """(workspace id, local address) of everything the platform has up."""
    rows = _docker("ps", "--filter", f"label={_LABEL}", "--filter", "label=cm6453.port", "--format", f'{{{{.Label "{_LABEL}"}}}}|{{{{.Label "cm6453.port"}}}}').stdout
    return [(ws_id, f"http://127.0.0.1:{port}") for ws_id, _, port in (line.partition("|") for line in rows.splitlines() if line)]


def logs(ws_id: str) -> str:
    done = _docker("logs", "--tail", "40", _names(ws_id)["app"])
    return (done.stdout + done.stderr)[-2500:] if done.returncode == 0 else ""


def run_command(ws_dir: Path, meta: dict, command: str) -> str:
    """One command in a throw-away, offline container on a copy of the project; its output."""
    _need_docker()
    service = meta.get("service")
    image = service_run.LANGUAGES[service["language"]].image if service else "node:22-slim" if command.split()[0] in ("node", "npm", "npx") else _WEB_IMAGE
    with tempfile.TemporaryDirectory(prefix="cm6453_cmd_", ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp) / "ws"
        shutil.copytree(ws_dir, stage, ignore=shutil.ignore_patterns(".history", ".git", ".data"))
        done = _docker("run", "--rm", "--network", "none", *_LIMITS[:-2], "-v", f"{stage.resolve()}:/app", "-w", "/app", "-e", "HOME=/tmp",
                       image, "sh", "-c", f"timeout 90 {command}", timeout_s=150)
    output = (done.stdout + done.stderr).strip()[-3000:]
    return f"{output or '(çıktı yok)'}\n[çıkış kodu {done.returncode}]"
