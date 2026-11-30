"""After an upload "find the bug and give it back as a zip": the imported project is changed, checked and offered as a zip."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator


async def stream(ws_id: str, prompt: str) -> AsyncIterator[str]:
    import workspace_builder as wb
    import workspace_checks

    yield "\nHata aranıyor ve düzeltiliyor...\n"
    changed: list[str] = []
    async for event in wb.stream_iterate_project(ws_id, prompt.strip()):
        if event["type"] == "file_done":
            changed.append(event["path"])
            yield f"- `{event['path']}` değiştirildi\n"
    ws_dir = wb.safe_workspace_dir(ws_id)
    left = await asyncio.to_thread(workspace_checks.static_problem, ws_dir)
    if not changed:
        yield "\n**Hiçbir dosya değişmedi:** düzeltme üretilemedi. Hatayı tarif edersen tekrar denerim.\n"
    elif left:
        yield f"\n**Dosyalar değişti ama hâlâ bir hata görünüyor:** {left[1][:200]}\n"
    else:
        yield "\nDeğişen dosyalarda sözdizimi ve tanımsız ad denetimi temiz. Davranışı kendin de deneyerek doğrula.\n"
    yield f"\n- [Düzeltilmiş projeyi indir (.zip)](/api/studio/workspaces/{ws_id}/download.zip)\n"
