"""One service through its life: language switch, screen and look, an added function, database, CI/CD and no repository."""

import asyncio
import json

import httpx
import pytest

import ci_flow
import github_flow
import project_check
import project_run
import service_builder
import service_extend
import service_kit
import service_revise
import service_run
import service_ui
import workspace_builder as wb

pytestmark = pytest.mark.integration

_RESOURCES = [{"name": "books", "fields": {"title": "string", "stock": "integer"}}]
_ANSWER = ('```python\ndef handle(method, parts, headers, raw, db):\n    if method == "GET" and parts == ["reports", "low"]:\n'
           '        found = sorted((b for b in db.all("books") if b["stock"] < 3), key=lambda b: b["stock"])\n        return 200, {"items": found}\n    return None\n```\n'
           '```json\n{"actions": [{"label": "Az kalanlar", "method": "GET", "path": "/reports/low"}], "check": {"setup": [{"resource": "books", "record": {"title": "a", "stock": 1}},'
           ' {"resource": "books", "record": {"title": "b", "stock": 9}}], "method": "GET", "path": "/reports/low", "status": 200, "expect": {"items.length": 1, "items.0.title": "a"}}}\n```')


def _service(ws, language="python"):
    contract = service_builder.crud_contract("Kitap", _RESOURCES)
    service_kit.install(ws, language, "crud")
    (ws / "test_api.py").write_text(contract.test, encoding="utf-8")
    (ws / "resources.json").write_text(contract.resources, encoding="utf-8")
    meta = {"id": ws.name, "name": "Kitap", "service": {"language": language, "kind": "crud", "database": ""}}
    wb.save_workspace_meta(ws, meta)
    return meta


@pytest.mark.parametrize(("said", "kind"), [
    ("bu dili beğenmedim, go ile yaz", "language"), ("node ile yaz", "language"), ("yazdığın dili beğenmedim", "language"),
    ("tasarımı beğenmedim, daha modern olsun", "design"), ("bir arayüz ekle", "design"), ("renkler koyu olsun, menü solda", "design"),
    ("stoğu 3'ten az olan kitapları sıralayan bir rapor ekle", "function"), ("stok eksi olamaz", "rule"), ("go nedir?", ""), ("teşekkürler", ""),
])
def test_what_a_message_asks_of_a_service(tmp_path, said, kind):
    _service(tmp_path)
    assert service_revise.kind_of(tmp_path, said) == kind


def test_a_named_colour_and_side_menu_are_applied_and_text_stays_readable():
    theme = service_ui.theme_from({"text": "#ffffff", "bg": "#fefefe", "card": "#ffffff"}, service_ui._DEFAULT, "ana renk mor olsun, menü solda")
    assert theme["main"] == "#7c3aed" and theme["layout"] == "yan" and service_ui.contrast(theme["text"], theme["card"]) >= 4.5


def test_the_screen_works_against_the_running_service(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    if not project_run.docker_ready():
        pytest.skip("Docker yok")
    ws = tmp_path / "ekran-deneme"
    ws.mkdir()
    meta = _service(ws)
    service_ui.write(ws, "Kitap", dict(service_ui._DEFAULT))
    try:
        url = project_run.start(ws, meta)["url"]
        with sync_api.sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch()
            except sync_api.Error:
                pytest.skip("tarayıcı yok")
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.fill("input[name=title]", "Nutuk")
            page.fill("input[name=stock]", "4")
            page.click("form.entry button")
            page.wait_for_selector("tbody td >> text=Nutuk")
            page.click("tbody >> text=Sil")
            page.wait_for_selector("text=Kayıt yok")
            browser.close()
        assert not errors
        assert httpx.get(f"{url}/books", timeout=10).json() == {"items": []}
        assert "bütünlük denetimi: **ok**" in project_check.database_report(ws)
        assert "Yalnız okuma" in project_check.query(ws, "DELETE FROM books") and "sorgu çalıştı" in project_check.query(ws, "SELECT * FROM books").lower()
        report = project_check.smoke(ws, meta)
        assert "4/4 istek" in report and "curl -X POST" in report
    finally:
        project_run.stop(ws.name)


def test_an_added_function_is_proven_and_survives_the_old_tests(tmp_path):
    language = service_run.LANGUAGES["python"]
    if not service_run.available(language):
        pytest.skip("Docker yok")
    _service(tmp_path)

    async def run(answer):
        async def generate(_system, _ask):
            return answer

        return [e async for e in service_extend.add(tmp_path, language, "az kalanları raporla", generate)][-1]

    assert not asyncio.run(run(_ANSWER.replace('"items.length": 1', '"items.length": 5')))["kept"]  # a wrong expectation is not accepted
    assert "return None" in (tmp_path / "extra.py").read_text(encoding="utf-8")
    kept = asyncio.run(run(_ANSWER))
    assert kept["kept"] and "reports" in (tmp_path / "extra.py").read_text(encoding="utf-8")


def test_switching_language_keeps_the_resources_and_passes(tmp_path):
    if not service_run.available(service_run.LANGUAGES["go"]):
        pytest.skip("Go imajı yok")
    meta = _service(tmp_path)
    lost, _ = service_revise._rebuild(tmp_path, meta, "go")
    assert lost == [] and (tmp_path / "handler.go").is_file() and not (tmp_path / "handler.py").exists()
    passed, report = service_run.verify(tmp_path, service_run.LANGUAGES["go"])
    assert passed, report


def test_ci_files_are_written_and_the_pipeline_runs_here(tmp_path):
    yaml = pytest.importorskip("yaml")
    meta = _service(tmp_path)
    ci_flow.write(tmp_path, meta)
    workflow = yaml.safe_load((tmp_path / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert list(workflow["jobs"]) == ["test", "yayinla"] and workflow["jobs"]["yayinla"]["needs"] == "test"
    assert yaml.safe_load((tmp_path / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["app"]["build"] == "."
    assert "deposu yok" in ci_flow.status(tmp_path)
    if not project_run.docker_ready():
        pytest.skip("Docker yok")
    report = ci_flow.run(tmp_path, meta)
    assert "Sonuç: BAŞARILI" in report and "docker build" in report, report


def test_without_a_repository_nothing_is_opened_or_sent(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(github_flow, "commit", lambda *_a: "abc ilk")
    monkeypatch.setattr(github_flow, "remote", lambda _ws: "")
    monkeypatch.setattr(github_flow, "signed_in", lambda: True)
    monkeypatch.setattr(github_flow, "_run", lambda *a, **_k: calls.append(a))
    answer = github_flow.publish(tmp_path, "Kitap", "m")
    assert "önce depo açılmalı" in answer and "github deposu aç" in answer and calls == []
    assert json.dumps(calls) == "[]"


def test_a_function_that_needs_a_missing_field_adds_it(tmp_path):
    language = service_run.LANGUAGES["python"]
    if not service_run.available(language):
        pytest.skip("Docker yok")
    _service(tmp_path)
    answer = ('```python\ndef handle(method, parts, headers, raw, db):\n    if parts == ["reports", "cheap"]:\n'
              '        return 200, {"items": [b for b in db.all("books") if (b["price"] or 0) < 10]}\n    return None\n```\n'
              '```json\n{"new_fields": [{"resource": "books", "name": "price", "type": "number"}], "actions": [{"label": "Ucuzlar", "path": "/reports/cheap"}],'
              ' "check": {"setup": [{"resource": "books", "record": {"title": "a", "stock": 1, "price": 5}}], "path": "/reports/cheap", "expect": {"items.length": 1}}}\n```')

    async def run():
        async def generate(_system, _ask):
            return answer

        return [e async for e in service_extend.add(tmp_path, language, "ucuzları listele", generate)][-1]

    result = asyncio.run(run())
    assert result["kept"], result["report"]
    assert json.loads((tmp_path / "resources.json").read_text(encoding="utf-8"))[0]["fields"]["price"] == "number"


def test_an_old_database_gets_the_new_column(tmp_path, monkeypatch):
    import importlib.util

    from prompt_loader import load_prompt

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    (tmp_path / "store_copy.py").write_text(load_prompt("svc_store_python.py.txt"), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("store_copy", tmp_path / "store_copy.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    first = module.Store({"books": {"title": "string"}})
    first.insert("books", {"title": "a"})
    first.conn.close()
    second = module.Store({"books": {"title": "string", "stock": "integer"}})
    assert second.all("books")[0]["stock"] is None and second.insert("books", {"title": "b", "stock": 2})["stock"] == 2
    second.conn.close()


def test_payment_service_gets_its_desk_and_a_real_flow_and_never_a_guess(tmp_path):
    ws = tmp_path / "odeme-deneme"
    ws.mkdir()
    service_kit.install(ws, "python", "payment")
    meta = {"id": ws.name, "name": "Ödeme", "service": {"language": "python", "kind": "payment", "database": ""}}
    wb.save_workspace_meta(ws, meta)
    assert service_revise.kind_of(ws, "kısmi iadeleri gösteren güzel bir tasarım yap") == "design"
    assert service_revise.kind_of(ws, "taksit özelliği ekle") == "function"
    service_ui.write(ws, "Ödeme", dict(service_ui._DEFAULT))
    assert "Tahsil et" in (ws / "ui" / "app.js").read_text(encoding="utf-8")
    sync_api = pytest.importorskip("playwright.sync_api")
    if not project_run.docker_ready():
        pytest.skip("Docker yok")
    try:
        report = project_check.smoke(ws, meta)
        assert "5/5 istek" in report and "Idempotency-Key" in report, report
        url = next(url for name, url in project_run.running() if name == ws.name)
        with sync_api.sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch()
            except sync_api.Error:
                pytest.skip("tarayıcı yok")
            page = browser.new_page()
            page.goto(url)
            key = page.get_by_label("Ödeme anahtarı")
            key.fill(project_run.service_keys(ws)["PAYMENT_API_KEY"])
            key.press("Tab")
            page.fill("input[name=amount]", "25")
            page.click("form.entry button")
            page.click("text=Tahsil et")
            page.wait_for_selector("text=Tahsil edildi.")
            browser.close()
    finally:
        project_run.stop(ws.name)
