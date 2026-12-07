"""Every service skeleton passes the black-box test in Docker; wrong code and compile errors are reported."""

import shutil
from pathlib import Path

import pytest

import service_builder
import service_kit
import service_run

pytestmark = pytest.mark.integration

_RESOURCES = [{"name": "products", "fields": {"name": "string", "stock": "integer", "price": "number", "active": "boolean"}}]


def _workspace(ws: Path, language: str, kind: str, *, sign_in: bool = False) -> Path:
    contract = service_builder.payment_contract() if kind == "payment" else service_builder.crud_contract("Stok", _RESOURCES)
    service_kit.install(ws, language, kind, sign_in=sign_in)
    (ws / "test_api.py").write_text(contract.test, encoding="utf-8")
    if contract.resources:
        (ws / "resources.json").write_text(contract.resources, encoding="utf-8")
    return ws


def _need_docker(key: str) -> service_run.Language:
    language = service_run.LANGUAGES[key]
    if not shutil.which("docker") or not service_run.available(language):
        pytest.skip("Docker ya da imaj yok")
    return language


@pytest.mark.parametrize("kind", ["payment", "crud"])
@pytest.mark.parametrize("key", [key for key in service_run.LANGUAGES if service_kit.has_skeleton(key)])  # the others are written by the model
def test_every_skeleton_passes_its_black_box_test(tmp_path, key, kind):
    language = _need_docker(key)
    ok, report = service_run.verify(_workspace(tmp_path, key, kind), language)
    assert ok, report


@pytest.mark.parametrize("key", ["python", "node"])
def test_sign_in_protects_writing(tmp_path, key):
    language = _need_docker(key)
    ok, report = service_run.verify(_workspace(tmp_path, key, "crud", sign_in=True), language)
    assert ok and "PASS giris yapmadan yazma 401" in report, report


def test_a_double_charging_service_is_caught(tmp_path):
    language = _need_docker("python")
    ws = _workspace(tmp_path, "python", "payment")
    code = (ws / "handler.py").read_text(encoding="utf-8")
    (ws / "handler.py").write_text(code.replace("    if earlier:\n", "    if False:\n"), encoding="utf-8")
    ok, report = service_run.verify(ws, language)
    assert not ok and "FAIL ayni Idempotency-Key" in report and service_run.score(report) > 15


def test_a_compile_error_is_reported(tmp_path):
    language = _need_docker("python")
    ws = _workspace(tmp_path, "python", "payment")
    (ws / "handler.py").write_text("def broken(:\n", encoding="utf-8")
    ok, report = service_run.verify(ws, language)
    assert not ok and report.startswith("DERLEME HATASI") and service_run.score(report) == -1


def test_the_language_is_read_from_the_request():
    assert [service_run.language_of(t) for t in ("go ile ödeme API", "Java ile servis", "node.js api", "javascript ile", "ödeme altyapısı")] == ["go", "java", "node", "node", "python"]
    assert [service_run.language_of(t) for t in ("C# ile api", "rust ile servis", ".NET servis")] == ["csharp", "rust", "csharp"]


def test_go_unused_imports_are_removed_by_a_program(tmp_path):
    import service_craft

    (tmp_path / "handler.go").write_text('package main\n\nimport (\n\t"fmt"\n\t"time"\n)\n\nfunc a() { fmt.Println(1) }\n', encoding="utf-8")
    report = '# command-line-arguments\n./handler.go:5:2: "time" imported and not used\n'
    assert service_craft.tidy(tmp_path, report)
    text = (tmp_path / "handler.go").read_text(encoding="utf-8")
    assert '"time"' not in text and '"fmt"' in text
    assert not service_craft.tidy(tmp_path, "main.go:3:1: undefined: x")
