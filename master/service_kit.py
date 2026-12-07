"""The files of a service that the platform writes itself, and the database schema that goes with them.

Payment and record keeping have exact contracts, so their code is a tested skeleton in every language; the model only
names the resources and fields and, in Python and Node.js, writes extra business rules.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import service_database
from prompt_loader import load_prompt

# language -> {file: prompt file}
_COMMON = {
    "python": {"server.py": "service_server_python.py.txt", "store.py": "svc_store_python.py.txt", "checks.py": "svc_check_python.py.txt"},
    "node": {"server.js": "service_server_node.js.txt", "store.js": "svc_store_node.js.txt", "checks.js": "svc_check_node.js.txt"},
    "go": {"server.go": "service_server_go.go.txt", "store.go": "svc_db_go.go.txt"},
    "java": {"Main.java": "service_server_java.java.txt", "Json.java": "service_json_java.java.txt", "Store.java": "svc_db_java.java.txt"},
    "rust": {"http.rs": "svc_http_rust.rs.txt", "store.rs": "svc_db_rust.rs.txt", "Cargo.toml": "svc_cargo.toml"},
    "csharp": {"app.csproj": "service_csproj.txt", "Store.cs": "svc_db_csharp.cs.txt"},
}
_CRUD = {
    "python": {"handler.py": "svc_crud_python.py.txt", "rules.py": "svc_rules_python.py.txt", "extra.py": "svc_extra_python.py.txt", "auth.py": "svc_noauth_python.py.txt"},
    "node": {"handler.js": "svc_crud_node.js.txt", "rules.js": "svc_rules_node.js.txt", "extra.js": "svc_extra_node.js.txt", "auth.js": "svc_noauth_node.js.txt"},
    "go": {"handler.go": "svc_crud_go.go.txt"},
    "java": {"Handler.java": "svc_crud_java.java.txt"},
    "rust": {"main.rs": "svc_crud_rust.rs.txt"},
    "csharp": {"Program.cs": "svc_crud_csharp.cs.txt"},
}
_PAYMENT = {
    "python": {"handler.py": "svc_pay_python.py.txt", "extra.py": "svc_extra_python.py.txt"},
    "node": {"handler.js": "svc_pay_node.js.txt", "extra.js": "svc_extra_node.js.txt"},
    "go": {"handler.go": "svc_pay_go.go.txt"},
    "java": {"Handler.java": "svc_pay_java.java.txt"},
    "rust": {"main.rs": "svc_pay_rust.rs.txt", "sha.rs": "svc_sha_rust.rs.txt"},
    "csharp": {"Program.cs": "svc_pay_csharp.cs.txt"},
}
_AUTH = {"python": ("auth.py", "svc_auth_python.py.txt"), "node": ("auth.js", "svc_auth_node.js.txt")}
RULE_LANGUAGES = ("python", "node")
PAYMENT_TABLES = [{"name": "payments", "fields": {"amount": "integer", "currency": "string", "status": "string", "refunded_amount": "integer", "idempotency_key": "string"}}]
_SQL = {
    "sqlite": ({"string": "TEXT", "integer": "INTEGER", "number": "REAL", "boolean": "INTEGER"}, '"', "TEXT PRIMARY KEY"),
    "postgres": ({"string": "TEXT", "integer": "BIGINT", "number": "DOUBLE PRECISION", "boolean": "BOOLEAN"}, '"', "TEXT PRIMARY KEY"),
    "mysql": ({"string": "TEXT", "integer": "BIGINT", "number": "DOUBLE", "boolean": "BOOLEAN"}, "`", "VARCHAR(64) PRIMARY KEY"),
}


def supports_auth(language: str) -> bool:
    return language in _AUTH


_PROJECT_FILES = {"fsharp": {"app.fsproj": "svc_fsproj.txt"}, "vbnet": {"app.vbproj": "svc_vbproj.txt"}}


def has_skeleton(language: str) -> bool:
    return language in _CRUD


def build_files(language: str) -> dict[str, str]:
    """Only the build configuration of a language: which libraries the closed environment offers."""
    if language in _PROJECT_FILES:
        return _PROJECT_FILES[language]
    return {name: source for name, source in {**_COMMON.get(language, {}), **_CRUD.get(language, {})}.items() if name in ("Cargo.toml", "app.csproj")}


def install(ws_dir: Path, language: str, kind: str, *, sign_in: bool = False) -> list[str]:
    """Write the skeleton of the language and contract kind; the names of the files written."""
    files = {**_COMMON[language], **(_PAYMENT if kind == "payment" else _CRUD)[language]}
    if sign_in and kind == "crud" and language in _AUTH:
        name, prompt = _AUTH[language]
        files[name] = prompt
    for name, prompt in files.items():
        (ws_dir / name).write_text(load_prompt(prompt), encoding="utf-8")
    return list(files)


def schema(resources: list[dict[str, Any]], dialect: str) -> str:
    """CREATE TABLE statements for the resources; names are [a-z0-9_] by construction and still quoted."""
    types, quote, key = _SQL[dialect]
    out = [f"-- {dialect} şeması (platform üretti)"]
    for resource in resources:
        columns = [f"{quote}id{quote} {key}", *(f"{quote}{name}{quote} {types[kind]} NOT NULL" for name, kind in resource["fields"].items())]
        out.append(f"CREATE TABLE IF NOT EXISTS {quote}{resource['name']}{quote} (\n    " + ",\n    ".join(columns) + "\n);")
    return "\n\n".join(out) + "\n"


def compose(dialect: str, *, with_app: bool) -> str:
    """docker-compose.yml that starts the database (and the Python service, which creates its own tables)."""
    server = service_database.SERVERS[dialect]
    lines = ["# Parola .env dosyasından ya da ortamdan okunur: DB_PASSWORD=...", "services:", "  db:", f"    image: {server.image}", "    environment:",
             f"      {server.password_env}: ${{DB_PASSWORD:?DB_PASSWORD gerekli}}", f"      {server.database_env}: app", f'    ports: ["127.0.0.1:{server.port}:{server.port}"]',
             "    volumes:", f"      - dbdata:{server.folder}"]
    if with_app:
        lines += ["  app:", "    image: python:3.12-slim", "    working_dir: /app", '    volumes: [".:/app"]', "    environment:",
                  f"      DATABASE_URL: {service_database.url(dialect, '${DB_PASSWORD}')}", '      PORT: "8080"',
                  f"    command: sh -c \"pip install -q '{server.driver}' && python server.py\"", '    ports: ["127.0.0.1:8080:8080"]',
                  "    depends_on: [db]", "    restart: on-failure"]
    else:
        lines.insert(-1, f"      - ./db/schema.{dialect}.sql:/docker-entrypoint-initdb.d/schema.sql:ro")
    return "\n".join([*lines, "volumes:", "  dbdata:"]) + "\n"


def write_database_files(ws_dir: Path, resources: list[dict[str, Any]], dialects: list[str], language: str) -> list[str]:
    """db/schema.<dialect>.sql for each dialect and a compose file for the first server database."""
    folder = ws_dir / "db"
    folder.mkdir(exist_ok=True)
    written = []
    for dialect in dialects:
        (folder / f"schema.{dialect}.sql").write_text(schema(resources, dialect), encoding="utf-8")
        written.append(f"db/schema.{dialect}.sql")
    server = next((d for d in dialects if d != "sqlite"), "")
    if server:
        (ws_dir / "docker-compose.yml").write_text(compose(server, with_app=language == "python"), encoding="utf-8")
        written.append("docker-compose.yml")
    return written


def tables_of(kind: str, resources_json: str) -> list[dict[str, Any]]:
    return PAYMENT_TABLES if kind == "payment" else json.loads(resources_json or "[]")
