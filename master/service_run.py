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

import process_utils
import service_database
from prompt_loader import load_prompt
from workspace_builder_ops import META_FILENAME

_log = logging.getLogger(__name__)
TEST_IMAGE = "python:3.12-slim"
_LIMITS = [*process_utils.container_user(), "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--memory", "768m", "--cpus", "2", "--pids-limit", "256"]


@dataclass(frozen=True)
class Language:
    key: str
    image: str
    source: str  # the file the rules of the service live in
    build: str  # shell command run once; its failure is a compile error
    start: str


_TMP = "/tmp"  # noqa: S108, RUF100  # a folder inside the container
_JARS = "'/deps/*'"
# go, java, rust and csharp use a local toolchain image with their SQLite driver in it (prompts/sql_base_*.dockerfile)
TOOLCHAINS = {"go": "golang:1.23-alpine", "java": "eclipse-temurin:21-jdk-alpine", "rust": "rust:1-alpine", "csharp": "mcr.microsoft.com/dotnet/sdk:8.0-alpine"}
LANGUAGES = {
    "python": Language("python", "python:3.12-slim", "handler.py", "python -m py_compile server.py handler.py", "python server.py"),
    "node": Language("node", "node:22-slim", "handler.js", "node --check server.js && node --check handler.js", "node server.js"),
    "go": Language("go", "cm6453-sql-go:1", "handler.go", f"cp /deps/go.mod /deps/go.sum . && go build -o {_TMP}/app server.go handler.go store.go", f"{_TMP}/app"),
    "java": Language("java", "cm6453-sql-java:1", "Handler.java", f"javac -cp {_JARS} -d {_TMP}/classes Main.java Json.java Store.java Handler.java", f"java -cp {_TMP}/classes:{_JARS} Main"),
    "rust": Language("rust", "cm6453-sql-rust:1", "main.rs", f"cp /deps/Cargo.lock . && cargo build --release --offline -q && cp /deps/target/release/app {_TMP}/app", f"{_TMP}/app"),
    "csharp": Language("csharp", "cm6453-sql-csharp:1", "Program.cs", f"dotnet build -nologo -v q --source /deps/nuget -o {_TMP}/out", f"dotnet {_TMP}/out/app.dll"),
}


def toolchain_file(key: str) -> str:
    return load_prompt(f"sql_base_{key}.dockerfile")


def _build_toolchain(language: Language) -> bool:
    """Make the language's toolchain image once (this one step needs the internet)."""
    if language.key not in TOOLCHAINS:
        return True
    if _docker(["image", "inspect", language.image], 20).returncode == 0:
        return True
    if _docker(["image", "inspect", TOOLCHAINS[language.key]], 20).returncode != 0:
        return False  # the language was never installed here
    built = subprocess.run(["docker", "build", "-q", "-t", language.image, "-"], input=toolchain_file(language.key), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, check=False)  # noqa: S603, S607, RUF100  # fixed program, own recipe
    if built.returncode != 0:
        _log.warning("araç imajı kurulamadı (%s): %s", language.key, built.stderr[-500:])
    return built.returncode == 0

_ALIASES = (("csharp", r"c#|c ?sharp|\.net\b|asp\.net"), ("rust", r"\brust\b"), ("go", r"\bgo(?:lang)?\b"), ("java", r"\bjava\b(?!\s?script)"), ("node", r"node(?:\.?js)?\b|java\s?script|express"), ("python", r"python|fastapi|flask|django"))


_REJECTED_RE = r"(?:c#|\.net|[a-z+]+)(?:['\u2019]?\w+)?\s+(?:değil|kullanma\w*|istemiyorum|olmasın)"
_OTHER_LANGUAGES = {"php": "PHP", "ruby": "Ruby", "typescript": "TypeScript", "kotlin": "Kotlin", "swift": "Swift", "dart": "Dart", "scala": "Scala", "perl": "Perl", "elixir": "Elixir",
                    "haskell": "Haskell", "cobol": "COBOL", "fortran": "Fortran", "c\\+\\+": "C++", "cpp": "C++", "c": "C"}
_OTHER_DATABASES = {r"mongo\s?db|\bmongo\b": "MongoDB", r"\bredis\b": "Redis", r"\boracle\b": "Oracle", r"\bmssql\b|sql server": "SQL Server", r"cassandra": "Cassandra",
                    r"dynamo\s?db": "DynamoDB", r"firebase|firestore": "Firebase", r"couch\s?db": "CouchDB"}


def unsupported_language(request: str) -> str:
    """The name of a requested programming language the platform cannot write, "" when there is none."""
    import re

    low = re.sub(_REJECTED_RE, " ", request.lower())
    for word, name in _OTHER_LANGUAGES.items():
        mark = word if word == "c\\+\\+" else rf"\b{word}\b"
        after = r"\s+(?:ile|dil\w*)" if word == "c" else r"(?:['\u2019]?\w+)?\s+(?:ile\b|dil\w*|çevir\w*|(?:rest\s+)?(?:servis|api|backend|script|kod)\w*)"
        if re.search(rf"(?<![\w+#]){mark}{after}|\bin\s+{mark}", low):
            return name
    return ""


def unsupported_databases(request: str) -> list[str]:
    import re

    return [name for pattern, name in _OTHER_DATABASES.items() if re.search(pattern, request.lower())]


def refusal(language: str) -> str:
    return (f"**{language} ile yazamıyorum**, bu yüzden hiçbir şey kurmadım ve başka bir dille yerine yazmadım.\n\n"
            "Backend servisi kurabildiğim diller: Python, Node.js (JavaScript), Go, Java, Rust, C#. Tarayıcı uygulamaları HTML ve JavaScript ile yazılır.\n\n"
            "Bunlardan birini söyle (örnek: `aynı servisi python ile yaz`), hemen kurayım.")


def language_of(request: str) -> str:
    import re

    low = re.sub(_REJECTED_RE, " ", request.lower())
    return next((key for key, pattern in _ALIASES if re.search(pattern, low)), "python")


def _docker(args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)  # noqa: S603, S607, RUF100  # fixed program, own arguments


def available(language: Language) -> bool:
    import machine

    try:
        machine.ensure_docker()
        if not _build_toolchain(language):
            return False
        return all(_docker(["image", "inspect", image], 20).returncode == 0 for image in (language.image, TEST_IMAGE))
    except (OSError, subprocess.TimeoutExpired):
        return False


def database_of(ws_dir: Path) -> str:
    """"postgres" or "mysql" when the workspace's service was written for that server, "" for its own file."""
    try:
        meta = json.loads((ws_dir / META_FILENAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str((meta.get("service") or {}).get("database") or "")


def start_database(network: str, name: str, kind: str) -> list[str]:
    """The database server on the given network, ready; the `docker run` options the service needs to reach it."""
    password = secrets.token_hex(12)
    server = service_database.SERVERS[kind]
    started = _docker(["run", "-d", "--name", name, "--network", network, "--network-alias", "db", "--memory", "768m",
                       *service_database.server_options(kind, password), server.image], 240)
    if started.returncode != 0:
        raise OSError(f"{server.label} açılamadı: {started.stderr[-300:]}")
    service_database.wait_ready(name, kind)
    return service_database.app_options(kind, password)


def verify(ws_dir: Path, language: Language, test_file: str = "test_api.py", port: int = 8080) -> tuple[bool, str]:
    """(every check passed, the report). The report starts with DERLEME/BAŞLATMA when the service never ran."""
    name = f"svc-{uuid.uuid4().hex[:10]}"
    database = database_of(ws_dir)
    with tempfile.TemporaryDirectory(prefix="cm6453_svc_") as tmp:
        stage = Path(tmp) / "ws"
        shutil.copytree(ws_dir, stage, ignore=shutil.ignore_patterns(".history", ".git", "node_modules", "data"))
        mount = ["-v", f"{stage.resolve()}:/app", "-w", "/app", "-e", f"PORT={port}", "-e", "WEBHOOK_SECRET=test-secret", "-e", "PAYMENT_API_KEY=test-key", "-e", "REGISTRATION=open", "-e", f"HOME={_TMP}"]
        try:
            built = _docker(["run", "--rm", "--network", "none", *_LIMITS, *mount, language.image, "sh", "-c", language.build], 240)
            if built.returncode != 0:
                return False, "DERLEME HATASI:\n" + (built.stderr or built.stdout)[-2500:]
            _docker(["network", "create", "--internal", name], 60)
            extra: list[str] = []
            if database:
                service_database.install_driver(stage, database)
                extra = start_database(name, f"{name}-db", database)
            started = _docker(["run", "-d", "--name", name, "--network", name, "--network-alias", "service", *_LIMITS, *mount, *extra, language.image,
                               "sh", "-c", f"{language.build} && {language.start}"], 120)
            if started.returncode != 0:
                return False, "BAŞLATMA HATASI:\n" + started.stderr[-2000:]
            tested = _docker(["run", "--rm", "--network", name, *_LIMITS, "-v", f"{stage.resolve()}:/app", "-w", "/app", "-e", "WEBHOOK_SECRET=test-secret", "-e", "PAYMENT_API_KEY=test-key", "-e", "REGISTRATION=open",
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
