"""One plain generation for the capability exam (model_exam): the answer and the speed it was written at.

The exam measures a model as it is, so it asks Ollama directly (no cache, no fallback model, no routing); it lives here
because every call to the model server goes through the gateway package.
"""

from __future__ import annotations

from typing import Any


def generate(model: str, prompt: str, options: dict[str, Any], fmt: str | None = None, timeout_s: float = 300) -> tuple[str, float]:
    """(answer, tokens per second); RuntimeError when the model server refuses."""
    import httpx

    import config

    body: dict[str, Any] = {"model": model, "prompt": prompt, "stream": False, "keep_alive": "5m", "think": False, "options": options}
    if fmt:
        body["format"] = fmt
    data = httpx.post(f"{config.OLLAMA_URL}/api/generate", json=body, timeout=timeout_s).json()
    if data.get("error"):
        raise RuntimeError(str(data["error"]))
    seconds = data.get("eval_duration", 0) / 1e9
    return str(data.get("response", "")), (data.get("eval_count", 0) / seconds if seconds else 0.0)
