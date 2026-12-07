"""The distributed team: every role is played by the strongest installed model suited to it, not by one model for everything.

Each role lists the models it prefers, strongest first; the first one installed on the computer plays it. TEAM_<ROLE>_MODEL
overrides a role. Models that belong to other projects on the same computer are never picked.
"""

from __future__ import annotations

import os
import time

import httpx

import config

ROLES: dict[str, tuple[str, tuple[str, ...]]] = {
    "analyst": ("Gereksinim analisti", ("qwen3.5:9b", "qwen3.5:4b", "gemma4:e4b")),
    "architect": ("Veritabanı mimarı", ("qwen2.5-coder:7b", "qwen3.5:9b")),
    "critic": ("Eleştirmen (gereksinim denetçisi)", ("deepseek-r1:8b", "gemma4:e4b", "llama3.2:3b", "phi4-mini:latest")),
    "backend": ("Arka uç geliştirici", ("qwen2.5-coder:7b",)),  # only the coder that fits the card whole: speed matters more than polish
    "frontend": ("Arayüz geliştirici", ("qwen2.5-coder:7b",)),
}
_WEIGHTS = {"analyst": "requirements_analysis", "architect": "database_schema", "critic": "code_review", "backend": "backend", "frontend": "frontend"}
_SEEN: list[object] = [0.0, []]  # when the installed models were last asked for, and the answer


def installed() -> list[str]:
    if time.monotonic() - float(_SEEN[0]) > 60:  # seconds the list is kept
        try:
            found = [m["name"] for m in httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=5).json().get("models", [])]
        except (httpx.HTTPError, ValueError):
            found = []
        _SEEN[:] = [time.monotonic(), found]
    return list(_SEEN[1])  # type: ignore[arg-type]


def model(role: str) -> str:
    """The model that plays the role; the master model when none of the preferred ones is installed."""
    chosen = os.environ.get(f"TEAM_{role.upper()}_MODEL")
    if chosen:
        return chosen
    have = installed()
    candidates = [name for name in ROLES[role][1] if name in have]
    fits = {name: fit(role, name) for name in candidates}
    if candidates and None not in fits.values():  # every candidate examined: the best scores for this role win
        return max(candidates, key=lambda name: fits[name] or 0.0)
    return candidates[0] if candidates else config.MASTER_MODEL  # else the strongest first, as the role lists them


def fit(role: str, name: str) -> float | None:
    """How well the model's exam scores suit the role (weighted 0-100), None if it was not examined."""
    import model_exam
    import task_weights

    scores = model_exam.load_scores().get(name)
    if not scores:
        return None
    weights = task_weights.WEIGHTS.get(_WEIGHTS[role], {})
    return round(sum(scores.get(dim, 0) * weight for dim, weight in weights.items()), 1)


def roster(roles: tuple[str, ...] = tuple(ROLES)) -> list[dict[str, str]]:
    out = []
    for role in roles:
        name = model(role)
        out.append({"role": role, "title": ROLES[role][0], "model": name, "fit": fit(role, name)})
    return out


def said(members: list[dict[str, str]]) -> str:
    """"qwen3.5:9b (Gereksinim analisti) + ..." for the project page."""
    return " + ".join(f"{m['model']} ({m['title']})" for m in members)
