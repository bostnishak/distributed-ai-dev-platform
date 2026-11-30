"""What this computer has ready (Docker, Ollama, Git, GitHub sign-in) and opening Docker or Ollama when asked."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

import config
import github_flow
import project_run

_DOCKER_DESKTOP = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Docker" / "Docker" / "Docker Desktop.exe"


def ollama_models() -> list[str] | None:
    """The installed model names, or None when Ollama does not answer."""
    try:
        reply = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=5)
        reply.raise_for_status()
        return [m["name"] for m in reply.json().get("models", [])]
    except (httpx.HTTPError, ValueError, KeyError):
        return None


def status() -> str:
    models = ollama_models()
    docker = project_run.docker_ready()
    up = project_run.running() if docker else []
    lines = [
        f"- Docker: {'çalışıyor' if docker else 'kurulu ama kapalı (`docker aç` yaz)' if shutil.which('docker') else 'kurulu değil: https://www.docker.com/products/docker-desktop/'}",
        f"- Ollama: {f'çalışıyor, {len(models)} model' if models is not None else 'yanıt vermiyor (`ollama aç` yaz)' if shutil.which('ollama') else 'kurulu değil: https://ollama.com/download'}",
        f"- Git: {'kurulu' if shutil.which('git') else 'kurulu değil: https://git-scm.com/downloads'}",
        f"- GitHub: {'bağlı' if github_flow.signed_in() else 'bağlı değil (`github nasıl bağlanır` yaz)'}",
    ]
    lines += [f"- Çalışan proje `{ws_id}`: {url}" for ws_id, url in up]
    return "**Bu bilgisayarın durumu**\n" + "\n".join(lines)


def _detached(command: list[str]) -> None:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)  # noqa: S603, RUF100  # a fixed program of this computer


def open_docker() -> str:
    if project_run.docker_ready():
        return "Docker zaten çalışıyor."
    if _DOCKER_DESKTOP.is_file():
        _detached([str(_DOCKER_DESKTOP)])
    elif daemon := shutil.which("systemctl"):
        _detached([daemon, "--user", "start", "docker-desktop"])
    else:
        return "Docker Desktop bulunamadı. Kurmak için: https://www.docker.com/products/docker-desktop/"
    return "Docker Desktop açılıyor. Hazır olması yaklaşık bir dakika sürer; sonra `docker durumu` yazabilirsin."


def ensure_docker(wait_s: int = 150) -> bool:
    """Docker, opening Docker Desktop first when it is installed but closed."""
    if project_run.docker_ready():
        return True
    if not _local() or (not _DOCKER_DESKTOP.is_file() and not shutil.which("systemctl")):
        return False
    open_docker()
    deadline = time.time() + wait_s
    while time.time() < deadline:
        time.sleep(3)
        if project_run.docker_ready():
            return True
    return False


def ensure_ollama(wait_s: int = 25) -> bool:
    """Ollama, starting it first when it is installed on this computer but not answering."""
    if ollama_models() is not None:
        return True
    if not _local() or not shutil.which("ollama"):
        return False
    open_ollama()
    deadline = time.time() + wait_s
    while time.time() < deadline:
        time.sleep(1)
        if ollama_models() is not None:
            return True
    return False


def _local() -> bool:
    """Only this computer's own programs are started: not in CI, not when Ollama is on another machine."""
    return not os.environ.get("CI") and urlsplit(config.OLLAMA_URL).hostname in ("127.0.0.1", "localhost", "::1")


def open_ollama() -> str:
    if ollama_models() is not None:
        return "Ollama zaten çalışıyor."
    if exe := shutil.which("ollama"):
        _detached([exe, "serve"])
        return "Ollama başlatıldı. Birkaç saniye sonra `ollama durumu` yazabilirsin."
    return "Ollama bulunamadı. Kurmak için: https://ollama.com/download"
