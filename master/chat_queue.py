"""Tell the user when a chat request is waiting behind other model calls (one local model serves everyone)."""

from __future__ import annotations

import asyncio
import contextvars
import json
from collections.abc import AsyncIterator

import machine

_state = {"active": 0}
_PATIENCE_S = 1.5
_QUIET_S = 20.0  # silence this long reads as "it stopped answering"


def _status(message: str) -> str:
    return "data: " + json.dumps({"type": "status", "message": message}, ensure_ascii=False) + "\n\n"


def waiting_message(ahead: int) -> str:
    return f"Sırada bekliyor: önünde {ahead} istek var, yerel model sırayla çalışıyor..." if ahead > 0 else "Model hazırlanıyor..."


def _ollama_down() -> bool:
    return machine.ollama_models() is None


async def with_queue_notice(source: AsyncIterator) -> AsyncIterator:
    """Pass `source` through; if its first chunk takes long and others are active, emit one status line.

    Every step of the source runs in one context: a step that sets a context variable must be able to reset it later.
    """
    ahead = _state["active"]
    _state["active"] += 1
    step = None
    try:
        if await asyncio.to_thread(_ollama_down):
            yield _status("Ollama kapalıydı, açılıyor...")
            await asyncio.to_thread(machine.ensure_ollama)
        it = source.__aiter__()
        context, loop = contextvars.copy_context(), asyncio.get_running_loop()
        step = loop.create_task(it.__anext__(), context=context)
        done, _ = await asyncio.wait({step}, timeout=_PATIENCE_S)
        if not done and ahead > 0:
            yield _status(waiting_message(ahead))
        while True:
            quiet = 0.0
            while not (await asyncio.wait({step}, timeout=_QUIET_S))[0]:
                quiet += _QUIET_S
                yield _status(f"Hâlâ çalışıyorum ({quiet:.0f} sn sessiz); yerel model ya da derleme sürüyor...")
            try:
                yield step.result()
            except StopAsyncIteration:
                return
            step = loop.create_task(it.__anext__(), context=context)
    finally:
        _state["active"] -= 1
        if step is not None and not step.done():
            step.cancel()
