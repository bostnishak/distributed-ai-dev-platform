"""The tests the agents wrote for the project are run for real, in the closed sandbox, and recorded on the project.

The testing task's files under tests/ are run with pytest against the built backend (never on this computer directly:
the same hardened container the workspaces use). Each run is saved with its exit code, counts and the end of its output;
a failing run goes back to the integration agent as a fix, at most twice (PB-42), and what still fails is shown.
"""

from __future__ import annotations

import asyncio
import re
import tempfile
from pathlib import Path
from typing import Any

import db

MAX_ROUNDS = 2
_TIMEOUT_S = 120
_COUNT = re.compile(r"(\d+) (passed|failed|error|errors)\b")


def test_files(ws_dir: Path) -> list[Path]:
    """The agents' pytest files (a test file must hold at least one test function)."""
    return [f for f in sorted((ws_dir / "tests").glob("test_*.py")) if re.search(r"^\s*(?:async\s+)?def test_\w+", f.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)]


def _counts(output: str) -> tuple[int, int]:
    passed = failed = 0
    for number, kind in _COUNT.findall(output.splitlines()[-1] if output.strip() else ""):
        if kind == "passed":
            passed = int(number)
        else:
            failed += int(number)
    return passed, failed


def run_once(ws_dir: Path) -> dict[str, Any]:
    """One pytest run of the agents' tests in the sandbox: {exit_code, passed, failed, summary} or {skipped}."""
    import project_live
    import workspace_docker
    from sandbox import runner

    files = test_files(ws_dir)
    if not files:
        return {"skipped": True, "summary": "Ajanların yazdığı çalıştırılabilir test yok (tests/ altında def test_ fonksiyonu yok)."}
    if not workspace_docker.available():
        return {"skipped": True, "summary": "Docker yok: testler izole ortamda çalıştırılamadı (ana makinede çalıştırılmaz)."}
    packages = sorted({*project_live._packages(ws_dir), "pytest", "httpx"})
    with tempfile.TemporaryDirectory(prefix="cm6453_tests_") as tmp:
        stage = Path(tmp) / "ws"
        workspace_docker._stage(ws_dir, packages, stage)
        command = ["env", "PYTHONPATH=/sandbox/.deps:/sandbox:/sandbox/backend", "DATA_DIR=/tmp", "PYTHONDONTWRITEBYTECODE=1",
                   "python", "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "-o", "addopts=", *(f"tests/{f.name}" for f in files)]
        res = runner.run_workspace_command(stage, command, read_only_mount=False, timeout_s=_TIMEOUT_S)
    output = (res.get("stdout") or "") + (res.get("stderr") or "")
    if res.get("timed_out"):
        return {"exit_code": -1, "passed": 0, "failed": 0, "summary": f"Testler {_TIMEOUT_S} sn içinde bitmedi."}
    passed, failed = _counts(res.get("stdout") or "")
    exit_code = int(res.get("exit_code", -1))
    if exit_code not in (0, 1) and not failed:
        failed = 1  # collection or import error: the tests did not run at all
    return {"exit_code": exit_code, "passed": passed, "failed": failed, "summary": output.strip()[-1500:]}


async def checked(project_id: int, ws_dir: Path, repair: Any, said: Any) -> list[str]:
    """Run, fix with `repair(faults)` and run again, at most MAX_ROUNDS runs; every run is saved; the notes for the user."""
    notes: list[str] = []
    for round_no in range(1, MAX_ROUNDS + 1):
        said(f"Ajanların testleri izole ortamda çalıştırılıyor (tur {round_no}/{MAX_ROUNDS})")
        result = await asyncio.to_thread(run_once, ws_dir)
        if result.get("skipped"):
            db.save_project_check(project_id, "agent_tests", round=round_no, exit_code=None, summary=result["summary"])
            return [result["summary"]]
        db.save_project_check(project_id, "agent_tests", round=round_no, **{k: result[k] for k in ("exit_code", "passed", "failed", "summary")})
        line = f"Ajan testleri (tur {round_no}): {result['passed']} geçti, {result['failed']} kaldı, çıkış kodu {result['exit_code']}."
        if result["exit_code"] == 0:
            return [*notes, line]
        notes.append(line)
        if round_no == MAX_ROUNDS or not await repair([f"Projenin kendi testleri başarısız (pytest çıktısının sonu):\n{result['summary'][-1200:]}"]):
            notes.append("Kalan test hataları düzeltilmedi; çıktı proje kaydında (project_checks). " + result["summary"].splitlines()[-1][:200] if result["summary"] else "")
            return notes
    return notes
