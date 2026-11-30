"""Classic games the platform ships tested: a local model spent ten minutes on a snake game that did not start.

The same request gets a working game in a second; what was asked beyond the template is said, so that it can be added.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from prompt_loader import load_prompt

_SNAKE_RE = re.compile(r"yılan\s+oyunu|\bsnake\b(?:\s+(?:game|oyunu))?", re.IGNORECASE)
_ELSE_RE = re.compile(r"python|pygame|\bjava\b|c#|unity|masaüstü|\.exe\b|terminal|komut satır|çok oyunculu|multiplayer|\b3 ?boyutlu|\b3d\b", re.IGNORECASE)


def wants(prompt: str) -> bool:
    return len(prompt) <= 500 and bool(_SNAKE_RE.search(prompt)) and not _ELSE_RE.search(prompt)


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
