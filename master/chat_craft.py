"""A chat the local model writes, server and page; the platform only runs it in the closed box and passes messages through it."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import app_craft
import service_builder
import service_craft
import service_run
from prompt_loader import load_prompt

_LANGUAGE = service_run.Language("python", "python:3.12-slim", "server.py", "python -m py_compile server.py", "python server.py")


async def stream_generate(prompt: str) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    title = "Sohbet Odası"
    ws_id = wb.make_workspace_id(title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    model, now = await app_craft.model_for(None), datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": title, "project_type": "web", "description": prompt[:180], "entry_point": "server.py", "web_database": True,
            "requested_dirs": ["static"], "model": model, "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "plan", "workspace": meta, "files": [{"path": path, "purpose": "sohbet"} for path in service_craft.CHAT_FILES]}
    test = load_prompt("chat_test.py.txt")
    (ws_dir / "test_api.py").write_text(test, encoding="utf-8")
    contract = service_builder.Contract(title, "chat", "Sohbet sunucusu ve sayfası.", test)
    warnings: list[str] = []
    async for event in service_craft.write(ws_dir, prompt, contract, _LANGUAGE, model):
        if event["type"] == "verdict":
            warnings = [*event["warnings"], "Sunucu mesaj testleriyle denendi; sayfanın görünümünü iki tarayıcıda kendin dene (`projeyi çalıştır`)."]
        else:
            yield event
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}
