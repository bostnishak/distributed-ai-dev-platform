""""projeyi test et": bring the project up, call it as a client would and show every command with its answer.
Also the health of its database and read-only SQL on it.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx

import project_run
import service_database
import service_run

_SAMPLES = {"string": "deneme", "integer": 3, "number": 4.5, "boolean": True}
_READ_RE = re.compile(r"^\s*(?:select|with|pragma\s+(?:table_info|integrity_check))\b", re.IGNORECASE)


def _call(client: httpx.Client, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None) -> tuple[str, int, str]:
    shown = f"curl -X {method} {str(client.base_url).rstrip('/')}/{path.lstrip('/')}" + "".join(f" -H '{k}: {v}'" for k, v in (headers or {}).items()) + (f" -d '{json.dumps(body, ensure_ascii=False)}'" if body is not None else "")
    try:
        reply = client.request(method, path, json=body, headers=headers)
    except httpx.HTTPError as exc:
        return shown, 0, str(exc)
    return shown, reply.status_code, reply.text[:400]


def _payment_flow(client: httpx.Client) -> list[tuple[str, int, str, bool]]:
    """A test payment taken, captured and partly refunded, and a refund that must be refused."""
    key = {"Idempotency-Key": uuid.uuid4().hex}
    order = {"amount": 1000, "currency": "TRY", "card_token": "tok_visa"}
    steps = []
    shown, status, text = _call(client, "POST", "/payments", order, key)
    steps.append((shown, status, text, status == 201))
    if status != 201:
        return steps
    payment = f"/payments/{json.loads(text)['id']}"
    for path, body, wanted in ((f"{payment}/capture", None, 200), (f"{payment}/refund", {"amount": 400}, 200), (f"{payment}/refund", {"amount": 900}, 409)):
        shown, status, text = _call(client, "POST", path, body)
        steps.append((shown, status, text, status == wanted))
    return steps


def _open_page(url: str) -> bool:
    """Open the app once in a headless browser, as a user would, so it can write its first data."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return False
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            page.goto(url, wait_until="load")
            page.wait_for_timeout(3500)
            browser.close()
        return True
    except Error:
        return False


def smoke(ws_dir: Path, meta: dict) -> str:
    """Start the project, send real requests, report each one; the project is left running."""
    info = project_run.start(ws_dir, meta)
    lines = [f"**Proje ayağa kaldırıldı:** {info['url']}", ""]
    steps: list[tuple[str, int, str, bool]] = []
    with httpx.Client(base_url=info["url"], timeout=15) as client:
        if info["kind"] == "static":
            shown, status, _ = _call(client, "GET", "/")
            steps.append((shown, status, "sayfa", status == 200))
        else:
            shown, status, text = _call(client, "GET", "/health")
            steps.append((shown, status, text, status == 200))
        if (meta.get("service") or {}).get("kind") == "payment":
            client.headers["Authorization"] = f"Bearer {project_run.service_keys(ws_dir)['PAYMENT_API_KEY']}"  # not shown in the commands
            steps += _payment_flow(client)
        resources_file = ws_dir / "resources.json"
        signed = any("auth_users" in p.read_text(encoding="utf-8") for p in ws_dir.glob("auth.*"))
        if resources_file.is_file() and not signed:
            for resource in json.loads(resources_file.read_text(encoding="utf-8"))[:2]:
                name, record = resource["name"], {k: _SAMPLES[v] for k, v in resource["fields"].items()}
                shown, status, text = _call(client, "POST", f"/{name}", record)
                steps.append((shown, status, text, status in (201, 409)))
                created = json.loads(text).get("id") if status == 201 else None
                shown, status, text = _call(client, "GET", f"/{name}")
                steps.append((shown, status, text, status == 200))
                if created:  # the check leaves no trace in the user's data
                    shown, status, text = _call(client, "DELETE", f"/{name}/{created}")
                    steps.append((shown, status, text, status == 200))
        elif meta.get("web_database"):
            opened = _open_page(info["url"])
            shown, status, text = _call(client, "GET", "/api/state")
            stored = status == 200 and '"state": {}' not in text
            steps.append((f"(sayfa tarayıcıda açıldı) {shown}" if opened else shown, status, text if stored else "veritabanı boş: sayfa veri yazamadı", stored))
    for shown, status, text, ok in steps:
        lines.append(f"{'✓' if ok else '✗'} `{shown}` → {status} {text[:110]}")
    if signed:
        lines.append("Giriş korumalı olduğu için yazma istekleri denenmedi.")
    failed = sum(not ok for *_, ok in steps)
    lines.append("")
    lines.append(f"**Sonuç:** {len(steps) - failed}/{len(steps)} istek beklendiği gibi." + ("" if not failed else " `logları göster` ile ayrıntıya bak.") + " Proje açık; kapatmak için `projeyi durdur`.")
    return "\n".join(lines)


def _database(ws_dir: Path) -> Path | None:
    return next((p for p in (ws_dir / ".data" / "app.db", ws_dir / "data" / "app.db") if p.is_file()), None)


def _open(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)


def database_report(ws_dir: Path) -> str:
    if server := service_run.database_of(ws_dir):
        return service_database.report(project_run.database_container(ws_dir.name), server)
    path = _database(ws_dir)
    if path is None:
        documents = ws_dir / ".data" / "db.json"
        if documents.is_file():
            data = json.loads(documents.read_text(encoding="utf-8"))
            counts = ", ".join(f"{k}: {len(v)}" for k, v in data.items())
            return f"Bu servis SQL değil `db.json` dosyası kullanıyor ({counts}). SQL istiyorsan `bunu python ile yaz` diyebilirsin."
        return "Henüz veritabanı dosyası yok: önce `projeyi çalıştır` ya da `projeyi test et` yaz. (Web uygulamasıysa önce `veritabanı ekle`.)"
    with closing(_open(path)) as conn:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        tables = [name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        lines = [f"**SQLite** (`{path.relative_to(ws_dir).as_posix()}`) — bütünlük denetimi: **{integrity}**", "", "| Tablo | Sütunlar | Kayıt |", "|---|---|---|"]
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            columns = ", ".join(row[1] for row in conn.execute(f"PRAGMA table_info({quoted})"))
            lines.append(f"| {table} | {columns} | {conn.execute(f'SELECT COUNT(*) FROM {quoted}').fetchone()[0]} |")  # noqa: S608, RUF100  # names come from the database itself and are quoted
    return "\n".join([*lines, "", "Sorgu için: `sql: SELECT * FROM tablo LIMIT 10` (yalnız okuma)."])


def query(ws_dir: Path, sql: str) -> str:
    server, path = service_run.database_of(ws_dir), _database(ws_dir)
    if not server and path is None:
        return "Bu projede henüz bir SQL veritabanı yok. Önce `projeyi çalıştır` yaz."
    if not _READ_RE.match(sql) or "auth_" in sql.lower():
        return "Yalnız okuma sorguları (SELECT) çalıştırılır; parola ve oturum tabloları gösterilmez."
    if server:
        return service_database.query(project_run.database_container(ws_dir.name), server, sql)
    try:
        with closing(_open(path)) as conn:  # opened read-only: a query cannot change anything
            cursor = conn.execute(sql.strip().rstrip(";"))
            rows = cursor.fetchmany(30)
            names = [d[0] for d in cursor.description or []]
    except sqlite3.Error as exc:
        return f"Sorgu hatası: {exc}"
    if not rows:
        return "Sorgu çalıştı, kayıt dönmedi."
    return "\n".join(["| " + " | ".join(names) + " |", "|" + "---|" * len(names), *("| " + " | ".join(str(v)[:40] for v in row) + " |" for row in rows)])
