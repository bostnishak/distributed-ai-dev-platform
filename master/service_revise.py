"""Changes to a backend service from the chat: a new business rule is written and proven; other edits are re-tested."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import chat_stream
import service_builder
import service_kit
import service_run
from prompt_loader import load_prompt


def _service(ws_dir: Path) -> dict:
    import workspace_builder as wb

    return wb.load_workspace_meta(ws_dir).get("service") or {}


def is_rule(ws_dir: Path, prompt: str) -> bool:
    """The message states a business rule and the service can carry one."""
    service = _service(ws_dir)
    return bool(service.get("kind") == "crud" and service.get("language") in service_kit.RULE_LANGUAGES and service_builder._RULE_RE.search(prompt) and "?" not in prompt)


def check(ws_dir: Path) -> list[str]:
    """What the service's own black-box test finds after an edit (empty for other projects or when Docker is off)."""
    service = _service(ws_dir)
    if not service:
        return []
    language = service_run.LANGUAGES[service["language"]]
    if not service_run.available(language):
        return []
    passed, report = service_run.verify(ws_dir, language)
    if passed:
        return []
    failed = [line for line in report.splitlines() if line.startswith("FAIL ")] or report.splitlines()[:2]
    return [f"Servis testleri başarısız: {' | '.join(failed[:3])[:300]}"]


async def _events(ws_dir: Path, prompt: str) -> AsyncIterator[str]:
    import assistant_stream_fastpaths as fp
    import github_flow
    import workspace_builder as wb

    meta = wb.load_workspace_meta(ws_dir)
    language = service_run.LANGUAGES[meta["service"]["language"]]
    if not await asyncio.to_thread(service_run.available, language):
        yield "Docker çalışmadığı için kuralı kanıtlayamam; `docker aç` yazıp tekrar iste."
        return
    model = await wb.pick_coder_model(None)
    resources = (ws_dir / "resources.json").read_text(encoding="utf-8")
    contract = service_builder.Contract(str(meta.get("name")), "crud", "", "", resources)
    name = "rules.py" if language.key == "python" else "rules.js"
    earlier = (ws_dir / name).read_text(encoding="utf-8")
    refused = ws_dir / "refused.json"
    earlier_examples = refused.read_text(encoding="utf-8") if refused.is_file() else ""

    async def generate(ask: str) -> str:
        return await wb._ollama_generate(model, load_prompt("service_rules.txt"), ask, num_predict=2500, temperature=0.2)

    wish = f"{prompt}\nÖnceki kurallar korunmalı." if earlier_examples else prompt
    async for event in service_builder.write_rules(ws_dir, wish, contract, language, generate):
        if event["type"] == "status":
            yield f"{event['message']}\n\n"
            continue
        if not event["kept"]:
            if earlier_examples:  # write_rules restored the file; the old examples come back too
                refused.write_text(earlier_examples, encoding="utf-8")
            yield "**Kural UYGULANAMADI:** güvenilir biçimde yazılamadı, servis eski haliyle duruyor. Kuralı daha açık yazabilirsin."
            return
        changed = (ws_dir / name).read_text(encoding="utf-8") != earlier
        version = wb.create_snapshot(ws_dir, prompt[:60])
        meta.update(versions=wb.list_snapshots(ws_dir), active_version=version["version"])
        wb.save_workspace_meta(ws_dir, meta)
        note = await asyncio.to_thread(github_flow.after_change, ws_dir, prompt, push=False)
        yield f"**Kural eklendi** ({'`' + name + '` güncellendi' if changed else 'kod zaten böyleydi'}); testler ve örnek ihlaller geçti. Çalışıyorsa `projeyi çalıştır` ile yeniden başlat.\n{note}"
        yield fp._attach_workspace_flags(wb, meta, wb.build_file_tree(ws_dir))


def stream(ws_dir: Path, prompt: str) -> AsyncIterator[str]:
    return chat_stream._events(_events(ws_dir, prompt), "servis-kurali", "proje")
