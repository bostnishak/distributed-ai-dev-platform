"""A small local image server for the platform: the part of the AUTOMATIC1111 API it calls, on Stable Diffusion 1.5.

Runs with its own Python (torch + diffusers, by default %USERPROFILE%\\sd-api); the platform starts it when a picture is
asked for. It listens on this computer only, loads the model on the first picture and frees the graphics card afterwards.
The model's own safety checker stays on.
"""

from __future__ import annotations

import base64
import gc
import io
import threading
from typing import Any

import torch
import uvicorn
from diffusers import EulerAncestralDiscreteScheduler, LCMScheduler, StableDiffusionPipeline
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

MODEL = "stable-diffusion-v1-5/stable-diffusion-v1-5"
# on the processor a picture takes minutes at full quality; this add-on needs 6 steps instead of 28
FAST_ADDON = "latent-consistency/lcm-lora-sdv1-5"
FAST_STEPS, FAST_CFG = 6, 1.5
NEEDED_BYTES = 4 * 1024**3  # free memory on the card needed to draw there
app = FastAPI()
_pipe: Any = None
_lock = threading.Lock()


class Txt2Img(BaseModel):
    prompt: str = Field(max_length=1000)
    negative_prompt: str = Field(default="", max_length=1000)
    steps: int = Field(default=28, ge=1, le=60)
    cfg_scale: float = Field(default=7.0, ge=1.0, le=20.0)
    width: int = Field(default=512, ge=256, le=768, multiple_of=8)
    height: int = Field(default=512, ge=256, le=768, multiple_of=8)
    seed: int = -1


def _card_has_room() -> bool:
    return torch.cuda.is_available() and torch.cuda.mem_get_info()[0] >= NEEDED_BYTES


def _load() -> Any:
    """On the graphics card when it has room; otherwise on the processor, so other work on the card is not disturbed."""
    global _pipe
    if _pipe is None:
        on_card = _card_has_room()
        pipe = StableDiffusionPipeline.from_pretrained(MODEL, variant="fp16", torch_dtype=torch.float16 if on_card else torch.float32)
        if on_card:
            pipe.scheduler = EulerAncestralDiscreteScheduler.from_config(pipe.scheduler.config)
            pipe.enable_model_cpu_offload()  # 8 GB is shared with the language models
        else:
            pipe.load_lora_weights(FAST_ADDON)
            pipe.scheduler = LCMScheduler.from_config(pipe.scheduler.config)
            pipe.is_fast = True
        _pipe = pipe
    return _pipe


@app.get("/sdapi/v1/options")
def options() -> dict[str, str]:
    return {"sd_model_checkpoint": MODEL}


@app.post("/sdapi/v1/txt2img")
def txt2img(asked: Txt2Img) -> dict[str, list[str]]:
    with _lock:
        pipe = _load()
        generator = None if asked.seed < 0 else torch.Generator("cpu").manual_seed(asked.seed)
        fast = getattr(pipe, "is_fast", False)
        out = pipe(asked.prompt, negative_prompt=asked.negative_prompt, num_inference_steps=FAST_STEPS if fast else asked.steps, guidance_scale=FAST_CFG if fast else asked.cfg_scale,
                   width=asked.width, height=asked.height, generator=generator)
        if out.nsfw_content_detected and any(out.nsfw_content_detected):
            raise HTTPException(422, "the picture was refused by the safety checker")
        buffer = io.BytesIO()
        out.images[0].save(buffer, format="PNG")
    return {"images": [base64.b64encode(buffer.getvalue()).decode("ascii")]}


@app.post("/sdapi/v1/unload-checkpoint")
def unload() -> dict[str, str]:
    global _pipe
    with _lock:
        _pipe = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    return {}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=7860, log_level="warning")
