"""The chat controls the project: commands are recognised, only the owner may use them, and they do what they say."""

import asyncio
import json
import shutil
import subprocess

import httpx
import pytest
from starlette.requests import Request

import arch_plan
import chat_actions
import github_flow
import host_gate
import project_run
import web_database
import workspace_requirements
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(("said", "action"), [
    ("projeyi çalıştır", "run"), ("uygulamayı localde ayağa kaldır", "run"), ("localhost linki ver", "run"), ("ağa aç", "lan"),
    ("telefondan açabileyim", "lan"), ("şunu telefonumdan görebilir miyim bir link verir misin", "lan"), ("projeyi durdur", "stop"), ("logları göster", "logs"), ("github'a at", "publish"),
    ("bu projeyi githuba yükle", "publish"), ("commit ve push yap", "publish"), ("github deposu: https://github.com/ab/cd", "publish"),
    ("commit at", "commit"), ("github nasıl bağlanır", "guide"), ("otomatik gönder", "auto_on"), ("otomatik gönderimi kapat", "auto_off"),
    ("paket kur: opencv-python-headless", "package"), ("veritabanı ekle", "database"), ("veriler kalıcı olsun", "database"),
    ("terminalde: python main.py", "command"), ("docker aç", "open_docker"), ("docker'ı başlat", "open_docker"), ("ollama aç", "open_ollama"),
    ("docker durumu", "status"), ("ollama çalışıyor mu", "status"),
])
def test_commands_are_recognised(said, action):
    assert chat_actions.parse(said) == action


@pytest.mark.parametrize("said", [
    "butonun rengini mavi yap", "kayıt formu çalışmıyor", "stok takip sitesi oluştur veritabanı olsun", "docker nedir", "github hakkında bilgi ver",
    "bir randevu uygulaması istiyorum", "fiyat listesini koymamışsın",
])
def test_changes_questions_and_new_projects_are_not_commands(said):
    assert chat_actions.parse(said) == ""


def _request(client: str, host: str, token: str = "") -> Request:
    headers = [(b"host", host.encode()), *([(b"x-admin-token", token.encode())] if token else [])]
    return Request({"type": "http", "method": "POST", "path": "/api/assistant/chat/stream", "headers": headers, "client": (client, 5000)})


def test_only_the_owner_may_touch_the_computer(monkeypatch):
    monkeypatch.setattr(host_gate.access_control, "_session_is_admin", lambda _r: False)
    monkeypatch.setattr(host_gate.config, "ADMIN_TOKEN", "dogru-anahtar")
    assert host_gate.is_operator(_request("127.0.0.1", "127.0.0.1:8000")) and host_gate.is_operator(_request("::1", "[::1]:8000"))
    assert not host_gate.is_operator(_request("127.0.0.1", "kotu-site.example:8000"))  # a name re-pointed at this machine
    assert not host_gate.is_operator(_request("100.64.0.9", "127.0.0.1:8000"))
    assert host_gate.is_operator(_request("100.64.0.9", "master:8000", "dogru-anahtar"))


def test_a_stranger_is_told_no(monkeypatch):
    monkeypatch.setattr(chat_actions, "perform", lambda *_a: pytest.fail("çalışmamalıydı"))
    reply = chat_actions.fastpath("github'a at", "[]", False)

    async def read():
        return "".join([part async for part in reply.body_iterator])

    assert "yalnız sunucunun çalıştığı bilgisayardan" in asyncio.run(read())


def test_without_a_project_it_says_so():
    assert "henüz bir proje yok" in chat_actions.perform("run", "projeyi çalıştır", "[]")


def test_plan_first_is_recognised_and_approval_is_only_an_approval():
    assert arch_plan.wants_plan("önce mimariyi göster sonra yap, stok takip uygulaması") and arch_plan.wants_plan("yapmadan önce anlat: bir blog sitesi")
    assert not arch_plan.wants_plan("stok takip uygulaması yap")
    assert arch_plan.is_approval("onaylıyorum") and arch_plan.is_approval("tamam, başla") and arch_plan.is_approval("bu planla devam et")
    assert not arch_plan.is_approval("tamam ama raporlar sayfası da olsun")
    data = {"title": "Stok", "kind": "web", "screens": [{"name": "Ürünler", "content": "tablo"}, {"name": "Giriş", "content": "form"}, {"name": "Rapor", "content": "grafik"}],
            "data": [{"name": "urunler", "fields": ["ad", "adet"]}], "rules": ["adet eksi olamaz"]}
    text = arch_plan.document("önce planı göster, stok uygulaması", data, [])
    assert "└── urunler (ad, adet)" in text and "| Ürünler | tablo |" in text and "adet eksi olamaz" in text
    built = arch_plan.build_request("önce planı göster, stok uygulaması", data)
    assert "Ekranlar: Ürünler, Giriş, Rapor." in built and "adet eksi olamaz" in built


def test_a_named_package_is_recorded_and_a_strange_name_refused(tmp_path):
    (tmp_path / "main.py").write_text("import cv2\nimport numpy\n", encoding="utf-8")
    assert {"opencv-python-headless", "numpy"} <= set(workspace_requirements.declared_packages(tmp_path))
    assert "eklendi" in workspace_requirements.add_package(tmp_path, "qrcode[pil]")
    assert "qrcode[pil]" in workspace_requirements.declared_packages(tmp_path)
    assert "geçerli" in workspace_requirements.add_package(tmp_path, "--index-url=http://x")


def test_commit_and_push_to_a_repository(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("git yok")
    for key, value in (("GIT_AUTHOR_NAME", "Deneme"), ("GIT_AUTHOR_EMAIL", "d@example.test"), ("GIT_COMMITTER_NAME", "Deneme"), ("GIT_COMMITTER_EMAIL", "d@example.test")):
        monkeypatch.setenv(key, value)
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n name = Deneme\n email = d@example.test\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    remote, project = tmp_path / "remote.git", tmp_path / "proje"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
    project.mkdir()
    (project / "index.html").write_text("<h1>a</h1>", encoding="utf-8")
    (project / ".env").write_text("X=1", encoding="utf-8")
    assert github_flow.after_change(project, "ilk", push=True) == ""  # no repository yet: nothing happens on its own
    assert "ilk kayıt" in github_flow.commit(project, "ilk kayıt")
    github_flow._git(project, "remote", "add", "origin", str(remote))
    (project / "index.html").write_text("<h1>b</h1>", encoding="utf-8")
    assert "Gönderildi" in github_flow.after_change(project, "başlık değişti", push=True)
    files = subprocess.run(["git", "--git-dir", str(remote), "ls-tree", "--name-only", "main"], check=True, capture_output=True, text=True).stdout.split()
    assert "index.html" in files and ".env" not in files


def test_nothing_is_sent_while_a_secret_is_in_the_files(tmp_path):
    (tmp_path / "app.py").write_text('API_KEY = "sk-' + "a" * 30 + '"\n', encoding="utf-8")
    assert github_flow.publish(tmp_path, "x", "m").startswith("**Göndermedim:**") and not (tmp_path / ".git").exists()


def test_without_sign_in_the_steps_are_shown(tmp_path, monkeypatch):
    monkeypatch.setattr(github_flow, "commit", lambda *_a: "abc ilk")
    monkeypatch.setattr(github_flow, "remote", lambda _ws: "")
    monkeypatch.setattr(github_flow, "signed_in", lambda: False)
    answer = github_flow.publish(tmp_path, "x", "m")
    assert "gh auth login" in answer and "https://github.com/signup" in answer


def _panel(ws):
    (ws / "js").mkdir()
    (ws / "index.html").write_text('<!doctype html><body><script src="js/ui.js"></script>\n</body>', encoding="utf-8")
    (ws / "js" / "ui.js").write_text(load_prompt("panel_ui.js.txt"), encoding="utf-8")


def test_a_web_app_gets_a_database_and_runs_with_it(tmp_path):
    ws = tmp_path / "deneme-uygulama"
    ws.mkdir()
    _panel(ws)
    meta: dict = {}
    assert "SQLite" in web_database.add(ws, meta, "veritabanı ekle") and meta["web_database"]
    assert 'src="js/sync.js"' in (ws / "index.html").read_text(encoding="utf-8")
    if not project_run.docker_ready():
        pytest.skip("Docker yok")
    try:
        url = project_run.start(ws, meta)["url"]
        state = {"urunler": [{"ad": "Kalem", "adet": 3, "etiket": ["a"]}], "sayac": 5}
        put = httpx.put(f"{url}/api/state", json={"state": state}, timeout=10)
        assert put.status_code == 200, put.text
        assert httpx.get(f"{url}/server.py", timeout=10).status_code == 404 and httpx.get(f"{url}/data/app.db", timeout=10).status_code == 404
        assert project_run.stop(ws.name)
        url = project_run.start(ws, meta)["url"]  # the data survives a restart
        assert httpx.get(f"{url}/api/state", timeout=10).json()["state"] == state
        assert ws.name in [name for name, _ in project_run.running()]
    finally:
        project_run.stop(ws.name)


def test_a_service_runs_offline_behind_one_local_port(tmp_path):
    import service_builder
    import service_kit

    if not project_run.docker_ready():
        pytest.skip("Docker yok")
    ws = tmp_path / "deneme-servis"
    ws.mkdir()
    service_kit.install(ws, "python", "crud")
    (ws / "resources.json").write_text(json.dumps([{"name": "notes", "fields": {"text": "string"}}]), encoding="utf-8")
    (ws / "test_api.py").write_text(service_builder.crud_contract("n", []).test, encoding="utf-8")
    meta = {"service": {"language": "python", "kind": "crud", "database": ""}}
    try:
        url = project_run.start(ws, meta)["url"]
        assert httpx.post(f"{url}/notes", json={"text": "kalıcı"}, timeout=10).status_code == 201
        project_run.stop(ws.name)
        url = project_run.start(ws, meta)["url"]
        assert httpx.get(f"{url}/notes", timeout=10).json()["items"][0]["text"] == "kalıcı"
        output = project_run.run_command(ws, meta, "python -c \"import urllib.request as u; u.urlopen('http://example.com', timeout=5)\"")
        assert "çıkış kodu 0" not in output  # no way out of the container
    finally:
        project_run.stop(ws.name)


def test_the_project_is_still_known_after_many_commands():
    import revise_chat

    history = [{"role": "assistant", "text": "x", "workspace": {"workspace": {"id": "ilk-proje"}}}]
    history += [{"role": "user", "text": "commit at"}, {"role": "assistant", "text": "tamam"}] * 12
    assert revise_chat.last_workspace_id(json.dumps(history)) == "ilk-proje"
