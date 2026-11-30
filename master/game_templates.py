"""Classic games the platform ships tested: a local model spent ten minutes on a snake game that did not start.

The same request gets a working game in a second; what was asked beyond the template is said, so that it can be added.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from prompt_loader import load_prompt

_SNAKE_RE = re.compile(r"yılan\s+oyunu|\bsnake\b(?:\s+(?:game|oyunu))?", re.IGNORECASE)
_ELSE_RE = re.compile(r"python|pygame|\bjava\b|c#|unity|masaüstü|\.exe\b|terminal|komut satır|çok oyunculu|multiplayer|\b3 ?boyutlu|\b3d\b", re.IGNORECASE)


def wants(prompt: str) -> bool:
    return len(prompt) <= 500 and bool(_SNAKE_RE.search(prompt)) and not _ELSE_RE.search(prompt)


_STEP_RE = re.compile(r"const STEP_MS = (\d+);")
_FIRST_RE = re.compile(r"const FIRST_MS = (\d+);")


def revise(ws_dir: Path, prompt: str) -> str:
    """What was changed for a request about the speed or the pause of the shipped snake game; "" for anything else."""
    path = ws_dir / "game.js"
    code = path.read_text(encoding="utf-8") if path.is_file() else ""
    step, first = _STEP_RE.search(code), _FIRST_RE.search(code)
    wants_speed = re.search(r"hızlan|hızlı|yavaş|\bhız", prompt, re.IGNORECASE)
    if not (step and first and (wants_speed or re.search(r"duraklat", prompt, re.IGNORECASE))):
        return ""
    if re.search(r"skor|renk|boyut|duvar|ses|engel|tema|düğme ekle", prompt, re.IGNORECASE):
        return ""  # more than speed and pause: the model's turn
    said = []
    if wants_speed and re.search(r"yavaş", prompt, re.IGNORECASE):
        code = _FIRST_RE.sub(f"const FIRST_MS = {min(int(first.group(1)) + 40, 300)};", code)
        said.append("Oyun artık daha yavaş başlıyor.")
    elif wants_speed:
        code = _STEP_RE.sub(f"const STEP_MS = {min(int(step.group(1)) + 4, 20)};", code)
        said.append(f"Her yemde hızlanma artırıldı (adım başına {step.group(1)} ms yerine {min(int(step.group(1)) + 4, 20)} ms).")
    if re.search(r"duraklat", prompt, re.IGNORECASE):
        said.append("Duraklatma zaten var: Boşluk ya da P tuşu ve \"Duraklat\" düğmesi.")
    path.write_text(code, encoding="utf-8")
    return " ".join(said)


async def stream_generate(prompt: str) -> AsyncIterator[dict[str, Any]]:
    import done_gate
    import workspace_builder as wb

    ws_id = wb.make_workspace_id("Yılan Oyunu")
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": "Yılan Oyunu", "project_type": "game", "description": prompt[:180], "entry_point": "index.html",
            "requested_dirs": [], "model": "platform-sablonu", "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    files = [{"path": "index.html", "purpose": "oyun sayfası"}, {"path": "game.js", "purpose": "oyun"}, {"path": "styles.css", "purpose": "görünüm"}]
    yield {"type": "plan", "workspace": meta, "files": files}
    (ws_dir / "index.html").write_text(load_prompt("game_snake.html.txt") + "\n", encoding="utf-8")
    (ws_dir / "game.js").write_text(load_prompt("game_snake.js.txt") + "\n", encoding="utf-8")
    (ws_dir / "styles.css").write_text(load_prompt("game_snake.css.txt") + "\n", encoding="utf-8")
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    warnings = ["Not: oyunu model yazmadı; platformun sınanmış yılan oyunu kondu: skor, en yüksek skor, her yemde hızlanma, duraklatma, yeniden başlatma, klavye ve dokunmatik düğmeler. "
                "Başka bir özellik ya da görünüm istersen yaz, bu oyunun üstüne ekleyeyim."]
    done = {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}
    yield await done_gate.apply(ws_dir, done)
