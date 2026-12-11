"""The agents' own tests are run in the sandbox, recorded on the project and repaired at most twice (audit finding 3)."""

import asyncio

import pytest

import db
import project_tests

pytestmark = pytest.mark.integration


def test_only_files_with_a_test_function_count(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
    (tmp_path / "tests" / "test_b.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8")
    assert [f.name for f in project_tests.test_files(tmp_path)] == ["test_a.py"]
    assert project_tests._counts("..F\n1 failed, 2 passed in 0.1s") == (2, 1)


def test_failing_tests_are_recorded_repaired_twice_at_most(client, tmp_path, monkeypatch):
    project_id = db.create_project("Test turu", "b", None)
    runs = iter([{"exit_code": 1, "passed": 1, "failed": 2, "summary": "E assert 1 == 2\n2 failed, 1 passed"},
                 {"exit_code": 1, "passed": 2, "failed": 1, "summary": "1 failed, 2 passed"}])
    monkeypatch.setattr(project_tests, "run_once", lambda _ws: next(runs))
    asked: list[list[str]] = []

    async def repair(faults):
        asked.append(faults)
        return True

    notes = asyncio.run(project_tests.checked(project_id, tmp_path, repair, lambda _line: None))
    checks = db.list_project_checks(project_id)
    assert len(asked) == 1 and "assert 1 == 2" in asked[0][0]  # one repair between the two runs, never a third run
    assert [c["round"] for c in checks] == [1, 2] and checks[-1]["exit_code"] == 1 and checks[-1]["failed"] == 1
    assert any("Kalan test hataları" in n for n in notes)


def test_without_tests_or_docker_nothing_is_claimed(client, tmp_path):
    project_id = db.create_project("Testsiz", "b", None)
    notes = asyncio.run(project_tests.checked(project_id, tmp_path, None, lambda _line: None))
    assert "test yok" in notes[0] and db.list_project_checks(project_id)[0]["exit_code"] is None
