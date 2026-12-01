""""Sadece kod": the answer is the code and nothing else, whatever the model added around it."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

_ASKED_RE = re.compile(r"\bsadece\s+kod\b|\byalnız(?:ca)?\s+kod\b|\bonly\s+(?:the\s+)?code\b|\bcode\s+only\b", re.IGNORECASE)
_BLOCK_RE = re.compile(r"```[\w+#-]*\n.*?```", re.DOTALL)
# where a demonstration of the code begins
_DEMO_RE = re.compile(r"\n(?:#\s*(?:örnek|test|kullanım|example|usage)\b[^\n]*|if __name__ == .__main__.:)[\s\S]*?(?=\n```)", re.IGNORECASE)


def trimmed(answer: str) -> str:
    """The code blocks of the answer without usage examples; the answer itself when it has no block."""
    blocks = _BLOCK_RE.findall(answer)
    if not blocks:
        return answer
    return "\n\n".join(_DEMO_RE.sub("", block) for block in blocks)


async def wrap(source: AsyncIterator[Any], prompt: str) -> AsyncIterator[Any]:
    """Pass the stream through; when only code was asked for, hold the words back until they can be trimmed."""
    if not _ASKED_RE.search(prompt):
        async for chunk in source:
            yield chunk
        return
    said: list[str] = []
    async for chunk in source:
        text = chunk.decode("utf-8", errors="ignore") if isinstance(chunk, (bytes, bytearray)) else str(chunk)
        try:
            event = json.loads(text[6:]) if text.startswith("data: ") else {}
        except ValueError:
            event = {}
        if event.get("type") == "token":
            said.append(str(event.get("content") or ""))
            continue
        if event.get("type") == "done" and said:
            yield "data: " + json.dumps({"type": "token", "content": trimmed("".join(said))}, ensure_ascii=False) + "\n\n"
            said = []
        yield chunk
    if said:
        yield "data: " + json.dumps({"type": "token", "content": trimmed("".join(said))}, ensure_ascii=False) + "\n\n"
