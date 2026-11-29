"""The black-box payment test passes a correct service, fails a wrong one, and compile errors are reported."""

import shutil
from pathlib import Path

import pytest

import service_run
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration

_REFERENCE = Path(__file__).parent / "fixtures" / "payment_reference.py"


def _workspace(tmp_path, code: str) -> Path:
    (tmp_path / "handler.py").write_text(code, encoding="utf-8")
    (tmp_path / "server.py").write_text(load_prompt("service_server_python.py.txt"), encoding="utf-8")
    (tmp_path / "test_api.py").write_text(load_prompt("service_payment_test.py.txt"), encoding="utf-8")
    return tmp_path


def _need_docker() -> service_run.Language:
    language = service_run.LANGUAGES["python"]
    if not shutil.which("docker") or not service_run.available(language):
        pytest.skip("Docker ya da imaj yok")
    return language


def test_a_correct_service_passes_every_check(tmp_path):
    language = _need_docker()
    ok, report = service_run.verify(_workspace(tmp_path, _REFERENCE.read_text(encoding="utf-8")), language)
    assert ok, report


def test_a_double_charging_service_is_caught(tmp_path):
    language = _need_docker()
    wrong = _REFERENCE.read_text(encoding="utf-8").replace("    if key in keys:\n", "    if False:\n")
    ok, report = service_run.verify(_workspace(tmp_path, wrong), language)
    assert not ok and "FAIL ayni Idempotency-Key" in report and service_run.score(report) > 15


def test_a_compile_error_is_reported(tmp_path):
    language = _need_docker()
    ok, report = service_run.verify(_workspace(tmp_path, "def broken(:\n"), language)
    assert not ok and report.startswith("DERLEME HATASI") and service_run.score(report) == -1


def test_the_language_is_read_from_the_request():
    assert [service_run.language_of(t) for t in ("go ile ödeme API", "Java ile servis", "node.js api", "javascript ile", "ödeme altyapısı")] == ["go", "java", "node", "node", "python"]
    assert [service_run.language_of(t) for t in ("C# ile api", "rust ile servis", ".NET servis")] == ["csharp", "rust", "csharp"]
