"""After an upload "find the bug and give it back as a zip": the imported project is changed, checked and offered as a zip."""

from __future__ import annotations

import ast
import asyncio
from collections.abc import AsyncIterator
from pathlib import Path


def _signatures(code: str) -> str:
    """Each function's name, parameters and docstring: what it should do, without how it does it now."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return ""
    return "\n".join(f"def {node.name}({ast.unparse(node.args)}):  # {ast.get_docstring(node) or ''}" for node in tree.body if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"))


async def _tried(ws_dir: Path, changed: list[str], prompt: str) -> str:
    import code_verify

    for relative in (c for c in changed if c.endswith(".py")):
        code = (ws_dir / relative).read_text(encoding="utf-8", errors="replace")
        wanted = _signatures(code)
        tests = await code_verify.tests_from_request(f"{prompt}\nFonksiyonların adından beklenen davranış, geçersiz giriş ve sınır durumları (örnek):\n{wanted}", [code]) if wanted else []
        if not tests:
            continue
        passed, log = await asyncio.to_thread(code_verify.run_tests, [code], tests)
        if passed:
            return f"`{relative}` için fonksiyon adlarından yazdığım testler yalıtılmış ortamda geçti (her durumu kanıtlamaz).\n"
        failed = "\n".join(line for line in log.splitlines() if line.startswith((">", "E ")))[:300]
        return f"**Dikkat:** `{relative}` için yazdığım testlerden biri geçmedi (kod da test de yanlış olabilir):\n```\n{failed}\n```\n"
    return "Davranışı sınayacak bir fonksiyon bulamadım; kendin deneyerek doğrula.\n"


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
        yield "\nDeğişen dosyalarda sözdizimi ve tanımsız ad denetimi temiz.\n"
        yield await _tried(ws_dir, changed, prompt)
    yield f"\n- [Düzeltilmiş projeyi indir (.zip)](/api/studio/workspaces/{ws_id}/download.zip)\n"
