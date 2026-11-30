"""The database servers a Python service can use (PostgreSQL, MySQL): how each is started, reached and looked into.

SQLite needs none of this. Passwords are random per project and are read inside the database container, never typed
into a command line on this computer.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import process_utils

_log = logging.getLogger(__name__)
_READY_S = 180
_ROWS = 30


@dataclass(frozen=True)
class Server:
    label: str
    image: str
    driver: str  # the Python package the service needs
    user: str
    port: int
    folder: str  # where the data lives inside the container
    password_env: str
    database_env: str
    ping: str  # shell command that succeeds once the server accepts network connections
    client: str  # shell command that runs the SQL given as $1, tab separated with a header row
    read_only: str  # the same, refusing every change
    tables: str


_MYSQL = 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot app --batch --default-character-set=utf8mb4'
SERVERS = {
    "postgres": Server(
        "PostgreSQL", "postgres:16-alpine", "psycopg[binary]", "postgres", 5432, "/var/lib/postgresql/data", "POSTGRES_PASSWORD", "POSTGRES_DB",
        "pg_isready -h 127.0.0.1 -U postgres -d app", 'psql -U postgres -d app -A -F "\t" -P footer=off -c "$1"',
        'PGOPTIONS="-c default_transaction_read_only=on" psql -U postgres -d app -A -F "\t" -P footer=off -c "$1"',
        "SELECT table_name, string_agg(column_name, ', ' ORDER BY ordinal_position) FROM information_schema.columns WHERE table_schema = 'public' GROUP BY table_name ORDER BY table_name"),
    "mysql": Server(
        "MySQL", "mysql:8.4", "pymysql[rsa]", "root", 3306, "/var/lib/mysql", "MYSQL_ROOT_PASSWORD", "MYSQL_DATABASE",
        'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysqladmin ping -h 127.0.0.1 --protocol=tcp -uroot', f'{_MYSQL} -e "$1"',
        f'{_MYSQL} --init-command="SET SESSION TRANSACTION READ ONLY" -e "$1"',
        "SELECT table_name, GROUP_CONCAT(column_name ORDER BY ordinal_position SEPARATOR ', ') FROM information_schema.columns WHERE table_schema = 'app' GROUP BY table_name ORDER BY table_name"),
}


def _docker(*args: str, timeout_s: float = 60) -> process_utils.ProcessResult:
    exe = shutil.which("docker")
    if not exe:
        raise OSError("Docker kurulu değil")
    return process_utils.run_process([exe, *args], timeout_s=timeout_s, max_output_chars=8000)


def server_options(kind: str, password: str) -> list[str]:
    """`docker run` options of the database container itself."""
    server = SERVERS[kind]
    return ["-e", f"{server.password_env}={password}", "-e", f"{server.database_env}=app"]


def url(kind: str, password: str) -> str:
    server = SERVERS[kind]
    scheme = "postgresql" if kind == "postgres" else kind
    return f"{scheme}://{server.user}:{password}@db:{server.port}/app"


def app_options(kind: str, password: str) -> list[str]:
    """`docker run` options the service needs to reach the database."""
    return ["-e", f"DATABASE_URL={url(kind, password)}", "-e", "PYTHONPATH=/app/.deps"]


def wait_ready(container: str, kind: str) -> None:
    deadline = time.time() + _READY_S
    while time.time() < deadline:
        if _docker("exec", container, "sh", "-c", SERVERS[kind].ping, timeout_s=20).returncode == 0:
            return
        if _docker("inspect", "-f", "{{.State.Running}}", container).stdout.strip() == "false":
            break
        time.sleep(1)
    log = _docker("logs", "--tail", "15", container)
    raise OSError(f"{SERVERS[kind].label} hazır olmadı:\n{(log.stdout + log.stderr)[-800:]}")


def install_driver(stage: Path, kind: str) -> None:
    """The driver, installed by a separate container that never sees the generated code run."""
    import workspace_docker

    driver = SERVERS[kind].driver
    deps = Path(tempfile.gettempdir()) / "cm6453_service_deps" / driver.split("[")[0]
    workspace_docker._pip_install(deps, [driver])
    if not (deps / ".ok").exists():
        raise OSError(f"{driver} kurulamadı (internet gerekir)")
    shutil.copytree(deps, stage / ".deps", dirs_exist_ok=True)


def _rows(container: str, command: str, sql: str) -> list[list[str]]:
    """The header row and the rows; ValueError carries the database's own error."""
    done = _docker("exec", container, "sh", "-c", command, "_", sql, timeout_s=60)
    if done.returncode != 0:
        raise ValueError((done.stderr or done.stdout).strip()[-400:])
    return [line.split("\t") for line in done.stdout.splitlines() if line]


def _running(container: str) -> bool:
    return _docker("inspect", "-f", "{{.State.Running}}", container).stdout.strip() == "true"


def report(container: str, kind: str) -> str:
    server = SERVERS[kind]
    if not _running(container):
        return f"{server.label} şu an çalışmıyor: önce `projeyi çalıştır` yaz."
    quote = '"' if kind == "postgres" else "`"
    lines = [f"**{server.label}** (`{server.image}`) — bağlantı: **ok**", "", "| Tablo | Sütunlar | Kayıt |", "|---|---|---|"]
    for table, columns in _rows(container, server.client, server.tables)[1:]:
        quoted = quote + table.replace(quote, quote * 2) + quote
        count = _rows(container, server.client, f"SELECT COUNT(*) FROM {quoted}")[1][0]  # noqa: S608, RUF100  # a name the database itself listed, quoted
        lines.append(f"| {table} | {columns} | {count} |")
    return "\n".join([*lines, "", "Sorgu için: `sql: SELECT * FROM tablo LIMIT 10` (yalnız okuma)."])


def query(container: str, kind: str, sql: str) -> str:
    """One read-only statement; the caller has already checked that it starts like a query."""
    server = SERVERS[kind]
    statement = sql.strip().rstrip(";").strip()
    if ";" in statement or "\\" in statement:
        return "Tek bir sorgu yaz (noktalı virgül ve ters bölü kullanılamaz)."
    if not _running(container):
        return f"{server.label} şu an çalışmıyor: önce `projeyi çalıştır` yaz."
    try:
        rows = _rows(container, server.read_only, statement)
    except ValueError as exc:
        return f"Sorgu hatası: {exc}"
    if len(rows) < 2:
        return "Sorgu çalıştı, kayıt dönmedi."
    names, found = rows[0], rows[1 : _ROWS + 1]
    return "\n".join(["| " + " | ".join(names) + " |", "|" + "---|" * len(names), *("| " + " | ".join(v[:40] for v in row) + " |" for row in found)])
