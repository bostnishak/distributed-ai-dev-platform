"""Builds and tests a generated HTTP service in Docker, whatever its language.

The service runs on an internal Docker network with no way out; a second, throw-away container runs the black-box
test against it. Compile errors, start errors and failed checks come back as text for the next repair.
"""

from __future__ import annotations

import logging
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
    source: str  # the one file the service lives in
    build: str  # shell command run once; its failure is a compile error
    start: str
    notes: str  # what the model is told about this language
    plumbing: tuple[tuple[str, str], ...] = ()  # (file, prompt file): fixed files the platform writes beside the source


_HANDLER = "Yalnız iş kurallarını yaz; HTTP sunucusu, yol ayrıştırma, kilit ve JSON çevirme HAZIR (değiştirme). parts: yolun parçaları, ör. /payments/ab12/capture -> [payments, ab12, capture]; id bir metindir (UUID), rakam olduğunu varsayma. headers küçük harfli adlarla gelir (idempotency-key, x-signature). Her işlevi bir kez tanımla. "

LANGUAGES = {
    "python": Language("python", "python:3.12-slim", "handler.py", "python -m py_compile server.py handler.py", "python server.py",
                       _HANDLER + "İmza: def handle(method: str, parts: list[str], headers: dict, raw: bytes) -> tuple[int, dict]. Modül düzeyinde veri tut. Yalnız standart kütüphane.",
                       plumbing=(("server.py", "service_server_python.py.txt"),)),
    "node": Language("node", "node:20-slim", "handler.js", "node --check server.js && node --check handler.js", "node server.js",
                     _HANDLER + "İmza: module.exports = function handle(method, parts, headers, raw) { ... return [status, nesne]; } raw bir Buffer. Yalnız yerleşik modüller (crypto), CommonJS.",
                     plumbing=(("server.js", "service_server_node.js.txt"),)),
    "go": Language("go", "golang:1.23-alpine", "handler.go", "GOCACHE=/tmp/c go build -o /tmp/app server.go handler.go", "/tmp/app",  # noqa: S108, RUF100  # inside the container
                   _HANDLER + "package main. İmza: func handle(method string, parts []string, headers map[string]string, raw []byte) (int, any). main yazma. "
                   "Yalnız standart kütüphane; kullanılmayan import ve değişken derlemeyi durdurur.",
                   plumbing=(("server.go", "service_server_go.go.txt"),)),
    "java": Language("java", "eclipse-temurin:21-jdk-alpine", "Handler.java", "javac -d /tmp/classes Main.java Json.java Handler.java", "java -cp /tmp/classes Main",  # noqa: S108, RUF100  # inside the container
                     _HANDLER + "public class Handler { static Result handle(String method, String[] parts, java.util.Map<String,String> headers, byte[] raw) throws Exception }. "
                     "record Result(int status, Object body) HAZIR. JSON için hazır Json.parse(String) (Map/List/String/Long/Double/Boolean; bozuksa IllegalArgumentException) ve cevapta Map döndür. "
                     "Tam sayı Long olarak gelir. main yazma, Json ve Result tanımlama.",
                     plumbing=(("Main.java", "service_server_java.java.txt"), ("Json.java", "service_json_java.java.txt"))),
    "rust": Language("rust", "rust:1-alpine", "main.rs", "rustc --edition 2021 -O -o /tmp/app main.rs", "/tmp/app",  # noqa: S108, RUF100  # inside the container
                     "Yalnız standart kütüphane: std::net::TcpListener ile HTTP/1.1'i kendin ayrıştır, her bağlantıya bir iş parçacığı. Cargo ve crate yok; "
                     "JSON ayrıştırıcıyı ve gerekiyorsa SHA-256/HMAC'i kendin yaz."),
    "csharp": Language("csharp", "mcr.microsoft.com/dotnet/sdk:8.0-alpine", "Program.cs",
                       "dotnet build -nologo -v q -o /tmp/out", "dotnet /tmp/out/app.dll",  # noqa: S108, RUF100  # inside the container
                       "ASP.NET Core minimal API (var app = WebApplication.Create(); app.MapGet...). NuGet paketi yok. app.Run(\"http://0.0.0.0:\" + port).",
                       plumbing=(("app.csproj", "service_csproj.txt"),)),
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


def verify(ws_dir: Path, language: Language, test_file: str = "test_api.py", port: int = 8080) -> tuple[bool, str]:
    """(every check passed, the report). The report starts with DERLEME/BAŞLATMA when the service never ran."""
    name = f"svc-{uuid.uuid4().hex[:10]}"
    with tempfile.TemporaryDirectory(prefix="cm6453_svc_") as tmp:
        stage = Path(tmp) / "ws"
        shutil.copytree(ws_dir, stage, ignore=shutil.ignore_patterns(".history", ".git", "node_modules"))
        mount = ["-v", f"{stage.resolve()}:/app", "-w", "/app", "-e", f"PORT={port}", "-e", "WEBHOOK_SECRET=test-secret", "-e", "HOME=/tmp"]
        try:
            built = _docker(["run", "--rm", "--network", "none", *_LIMITS, *mount, language.image, "sh", "-c", language.build], 240)
            if built.returncode != 0:
                return False, "DERLEME HATASI:\n" + (built.stderr or built.stdout)[-2500:]
            _docker(["network", "create", "--internal", name], 60)
            started = _docker(["run", "-d", "--name", name, "--network", name, "--network-alias", "service", *_LIMITS, *mount, language.image,
                               "sh", "-c", f"{language.build} && {language.start}"], 120)
            if started.returncode != 0:
                return False, "BAŞLATMA HATASI:\n" + started.stderr[-2000:]
            tested = _docker(["run", "--rm", "--network", name, *_LIMITS, "-v", f"{stage.resolve()}:/app", "-w", "/app", "-e", "WEBHOOK_SECRET=test-secret",
                              TEST_IMAGE, "python", test_file, f"http://service:{port}"], 180)
            report = (tested.stdout + tested.stderr)[-4000:]
            if tested.returncode != 0:
                logs = _docker(["logs", "--tail", "40", name], 30)
                report += "\nSUNUCU GÜNLÜĞÜ:\n" + (logs.stdout + logs.stderr)[-1500:]
            return tested.returncode == 0, report
        except subprocess.TimeoutExpired:
            return False, "BAŞLATMA HATASI: süre aşıldı (sunucu yanıt vermiyor ya da derleme çok uzun)"
        except OSError as exc:
            _log.warning("docker çalıştırılamadı: %s", exc)
            return False, "BAŞLATMA HATASI: Docker çalışmıyor"
        finally:
            for args in (["rm", "-f", name], ["network", "rm", name]):
                try:
                    _docker(args, 60)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    _log.warning("temizlik yapılamadı: %s", exc)


def score(report: str) -> int:
    """Passed checks; -1 when the service never ran, so that anything that runs is better."""
    import re

    found = re.search(r"SONUC (\d+)/(\d+)", report)
    return int(found.group(1)) if found else -1
