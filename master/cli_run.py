"""Use a generated command line program the way its user would: every menu choice and command, and a damaged data file.

Importing a program proves nothing about "list", "complete" or "delete". Each choice is run on its own in the sandbox,
on a copy of the project as delivered; a traceback means the program is broken, whatever its start-up looked like.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from prompt_loader import load_prompt

_NOT_CLI_RE = re.compile(r"\b(?:FastAPI|Flask|tkinter|pygame|streamlit|http\.server)\b")
_CHOICE_RE = re.compile(r"""print\(\s*f?["']\s*(\d{1,2})\s*[.):\-]""")
_COMMAND_RE = re.compile(r"""add_parser\(\s*["']([\w-]+)["']|sys\.argv\[1\]\s*==\s*["']([\w-]+)["']""")
_DATA_RE = re.compile(r"""["']([\w./-]+\.(?:json|csv|txt))["']""")
_MAX_RUNS = 16


def entry_of(ws_dir: Path) -> Path | None:
    """The program's entry file when it is a command line program, else None."""
    for name in ("main.py", "cli.py", "app.py", "run.py", "src/main.py"):
        path = ws_dir / name
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            if not _NOT_CLI_RE.search(text) and re.search(r"\binput\(|sys\.argv|argparse|\bclick\b", text):
                return path
    return None


def _sources(ws_dir: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted(ws_dir.rglob("*.py")) if not any(part.startswith(".") or part == "tests" for part in p.relative_to(ws_dir).parts))


def plan(ws_dir: Path, entry: Path) -> list[dict[str, Any]]:
    code = _sources(ws_dir)
    name = entry.relative_to(ws_dir).as_posix()
    choices = list(dict.fromkeys(_CHOICE_RE.findall(code)))
    commands = list(dict.fromkeys(a or b for a, b in _COMMAND_RE.findall(code)))
    runs = [{"label": "açılış", "entry": name, "args": [], "input": "", "damage": []}]
    runs += [{"label": f"menü seçimi {c}", "entry": name, "args": [], "input": f"{c}\n1\ndeneme\n1\n", "damage": []} for c in choices]
    runs += [{"label": f"komut '{c}'", "entry": name, "args": [c, *extra], "input": "1\n", "damage": []} for c in commands for extra in ([], ["1"])]
    data = [d for d in dict.fromkeys(_DATA_RE.findall(code)) if d != "requirements.txt" and ".." not in d and not d.startswith("/")]
    if data:
        first = [{"label": f"bozuk veri dosyasıyla {r['label']}", "damage": data[:3]} for r in runs[1:4]] or [{"label": "bozuk veri dosyasıyla açılış", "damage": data[:3]}]
        runs += [{**(runs[1 + i] if len(runs) > 1 + i else runs[0]), **change} for i, change in enumerate(first)]
    return runs[:_MAX_RUNS]


def failures(ws_dir: Path) -> list[list[str]] | None:
    """[(what was tried, error, where)] for the program; None when there is no command line program or no sandbox."""
    from sandbox import runner

    entry = entry_of(ws_dir)
    if entry is None:
        return None
    with tempfile.TemporaryDirectory(prefix="cm6453_cli_", ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp) / "ws"
        shutil.copytree(ws_dir, stage, ignore=shutil.ignore_patterns(".history", ".git", ".ai-os", "__pycache__"))
        (stage / ".cli_plan.json").write_text(json.dumps(plan(ws_dir, entry)), encoding="utf-8")
        (stage / ".cli_driver.py").write_text(load_prompt("cli_driver.py.txt"), encoding="utf-8")
        done = runner.run_workspace_command(stage, ["python", ".cli_driver.py"], timeout_s=120)
    found = re.search(r"^CLI_RESULT=(.*)$", str(done.get("stdout") or ""), re.MULTILINE)
    return json.loads(found.group(1)) if found else None


def said(found: list[list[str]]) -> str:
    return "; ".join(f"{label}: {error}" for label, error, _where in found[:4])


def problem(ws_dir: Path) -> tuple[Path, str] | None:
    """(file to repair, what to tell the model) for the repair loop."""
    found = failures(ws_dir)
    if not found:
        return None
    label, error, where = found[0]
    return entry_of(ws_dir), f"Program kullanılınca çöküyor ({label}): {error}\n{where}\nVeri dosyasının biçimi koda uymalı; bozuk ya da eksik veri dosyası boş listeyle karşılanmalı."  # type: ignore[return-value]
