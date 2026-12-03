"""OPS-24: Resource & Energy Management (Idle Model Unload Policy + Battery Power Profile Advisor)."""

from __future__ import annotations

IDLE_UNLOAD_SECONDS = 600.0  # 10 minutes default


MODEL_VRAM_GB: dict[str, float] = {
    "bge-m3:latest": 1.2,
    "qwen3:1.7b": 1.4,
    "llama3.2:3b": 2.2,
    "phi4-mini": 2.6,
    "qwen3.5:4b": 3.3,
    "gemma4:e4b": 4.2,
    "qwen2.5-coder:7b": 4.7,
    "cnc-ballooner": 5.2,
    "qwen3.5:9b": 6.6,
    "qwen2.5-coder:32b": 19.5,
    "deepseek-r1:32b": 20.0,
}


def estimate_model_vram_gb(model_name: str) -> float:
    norm = (model_name or "").strip().lower()
    if norm in MODEL_VRAM_GB:
        return MODEL_VRAM_GB[norm]
    for key, gb in MODEL_VRAM_GB.items():
        if key.split(":")[0] in norm:
            return gb
    return 4.5


