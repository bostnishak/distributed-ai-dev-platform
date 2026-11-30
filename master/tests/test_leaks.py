"""Nothing secret leaves a project, and the platform answers only to its own names."""

import pytest
from fastapi import HTTPException
from starlette.requests import Request

import github_flow
import host_names
import secret_rules
import service_builder
import service_kit
import user_api

pytestmark = pytest.mark.integration

_FILES = {
    "config.py": "DB_PASSWORD = 'Sup3rGizli!'\n", "ayarlar.js": "const apiSifre = 'qwerty123456';\n", "secrets.json": '{"password": "hunter2hunter2"}', "credentials.json": "{}",
    "config.env": "SMTP_PASS=qwerty123456\n", "id_rsa": "x", "anahtar.pem": "x", "veri.sqlite3": "x", "yedek.sql": "INSERT INTO users VALUES (1);", "musteriler.csv": "ad,tc,telefon\n",
    "settings.yaml": "jwt_secret: supersecretjwtkey123\n", "baglanti.py": "URL = 'postgres://u:S3cretPass@host/db'\n",
}


def test_every_kind_of_secret_file_and_value_is_found(tmp_path):
    for name, text in _FILES.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert {name for name, _ in secret_rules.findings(tmp_path)} == set(_FILES)


@pytest.mark.parametrize("language", ["python", "node", "go", "java", "rust", "csharp"])
def test_the_platforms_own_files_raise_no_alarm(tmp_path, language):
    for kind in ("crud", "payment"):
        ws = tmp_path / kind
        ws.mkdir()
        service_kit.install(ws, language, kind, sign_in=True)
        contract = service_builder.crud_contract("K", [{"name": "books", "fields": {"title": "string"}}]) if kind == "crud" else service_builder.payment_contract()
        (ws / "test_api.py").write_text(contract.test, encoding="utf-8")
        service_kit.write_database_files(ws, service_kit.tables_of(kind, contract.resources), ["postgres", "mysql"], language)
        assert secret_rules.findings(ws) == []


def test_values_are_hidden_but_the_names_stay_readable():
    shown = secret_rules.redact_personal("DB_PASSWORD=Sup3rGizli!\nAuthorization: Bearer abcdefghijklmnopqrstuvwx\nkart 4111 1111 1111 1111\nsiparis 1234567890123\n")
    assert "DB_PASSWORD=[GİZLİ]" in shown and "Sup3r" not in shown and "abcdefgh" not in shown and "[KART NO]" in shown and "1234567890123" in shown


def test_a_secret_is_never_committed_and_nothing_is_sent_while_history_holds_one(tmp_path):
    ws = tmp_path / "p"
    ws.mkdir()
    (ws / "index.html").write_text("<h1>a</h1>", encoding="utf-8")
    (ws / "config.py").write_text("DB_PASSWORD = 'Sup3rGizli!'\n", encoding="utf-8")
    try:
        github_flow.commit(ws, "ilk")
    except OSError as exc:
        pytest.skip(str(exc))
    assert "config.py" not in github_flow._git(ws, "ls-files").stdout.split()
    github_flow._git(ws, "add", "-f", "config.py")
    github_flow._git(ws, "commit", "-m", "elle")
    (ws / "config.py").write_text("import os\n", encoding="utf-8")
    github_flow._git(ws, "commit", "-am", "temiz")
    assert "geçmiş" in github_flow.refusal(ws)


@pytest.mark.parametrize(("host", "ok"), [("127.0.0.1:8000", True), ("localhost", True), ("[::1]:8000", True), ("192.168.1.5", True), ("master:8000", True), ("bilgisayar.local", True),
                                           ("kotu-site.example", False), ("127.0.0.1.kotu.example", False)])
def test_only_own_names_are_answered(host, ok):
    assert host_names.allowed(host) is ok


def test_without_accounts_personal_data_is_not_served_to_the_network(monkeypatch):
    monkeypatch.setattr(user_api.auth_service, "has_any_user", lambda: False)
    monkeypatch.delenv("ALLOW_ANONYMOUS_LAN", raising=False)
    stranger = Request({"type": "http", "headers": [], "client": ("192.168.1.30", 5000), "method": "GET", "path": "/"})
    with pytest.raises(HTTPException):
        user_api._enforce_user_access(stranger, "default")
    user_api._enforce_user_access(Request({"type": "http", "headers": [], "client": ("127.0.0.1", 5000), "method": "GET", "path": "/"}), "default")
