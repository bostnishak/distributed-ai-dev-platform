""""Önce mimariyi göster": the plan is drawn and documented first; code is written only after the user approves it."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import emoji_policy
import json_repair
import panel_plan
import wiki_ground
from prompt_loader import load_prompt

_ASK_RE = re.compile(
    r"önce\s+(?:\S+\s+){0,3}?(?:mimari\w*|iskelet\w*|taslağ\w*|taslak\w*|plan\w*)|(?:yapmadan|kodlamadan|başlamadan)\s+önce"
    r"|(?:mimari|iskelet)\w*\s+(?:ni\s+)?(?:çiz|göster|çıkar)\w*",
    re.IGNORECASE,
)
_APPROVE_RE = re.compile(
    r"^\s*(?:(?:tamam|evet|güzel|süper|olur)[,.!]?\s*)?(?:onaylıyorum|onaylandı|onay|başla(?:yabilirsin)?|uygundur|uygun|bu planla\s+(?:yap|başla|devam)\w*(?:\s+et)?|"
    r"(?:projeyi\s+)?(?:yap|oluştur|kodla)\w*|devam et)\s*[.!]*\s*$",
    re.IGNORECASE,
)


def wants_plan(prompt: str) -> bool:
    return bool(_ASK_RE.search(prompt))


def is_approval(prompt: str) -> bool:
    return bool(_APPROVE_RE.match(prompt))


def _text(value: Any, limit: int = 300) -> str:
    return " ".join(str(value or "").split())[:limit]


def _items(data: dict[str, Any], key: str, limit: int) -> list[Any]:
    value = data.get(key)
    return value[:limit] if isinstance(value, list) else []


def _screens(data: dict[str, Any]) -> list[tuple[str, str]]:
    return [(_text(s.get("name"), 28), _text(s.get("content"), 420)) for s in _items(data, "screens", 5) if isinstance(s, dict) and s.get("name") and s.get("content")]


def diagram(data: dict[str, Any]) -> str:
    """A text drawing that reads the same everywhere: pages (or endpoints) above, stored data below."""
    title = _text(data.get("title"), 40) or "Uygulama"
    screens = _screens(data)
    tables = [t for t in _items(data, "data", 6) if isinstance(t, dict) and t.get("name")]
    lines = [title, "│"]
    top = [name for name, _ in screens] or [f"/{_text(t['name'], 24)} (ekle · listele · güncelle · sil)" for t in tables]
    lines.append("├── " + ("Sayfalar" if screens else "Uç noktalar"))
    lines += [f"│   {'└' if i == len(top) - 1 else '├'}── {name}" for i, name in enumerate(top)]
    lines.append("└── Veri")
    for i, table in enumerate(tables):
        fields = ", ".join(_text(f, 20) for f in _items(table, "fields", 8))
        lines.append(f"    {'└' if i == len(tables) - 1 else '├'}── {_text(table['name'], 24)} ({fields})")
    return "\n".join(lines)


def document(request: str, data: dict[str, Any], sources: list[str]) -> str:
    parts = [f"# {_text(data.get('title'), 60) or 'Mimari'}", "", _text(data.get("summary"), 600), "", "## Mimari", "```", diagram(data), "```"]
    if screens := _screens(data):
        parts += ["", "## Sayfalar", "| Sayfa | İçerik |", "|---|---|", *(f"| {n} | {c.replace('|', '/')} |" for n, c in screens)]
    if rules := [_text(r) for r in _items(data, "rules", 10)]:
        parts += ["", "## Kurallar ve hesaplar", *(f"- {r}" for r in rules)]
    if steps := [_text(s) for s in _items(data, "steps", 8)]:
        parts += ["", "## Yapım sırası", *(f"{i}. {s}" for i, s in enumerate(steps, 1))]
    if questions := [_text(q) for q in _items(data, "questions", 3)]:
        parts += ["", "## Senin kararın gereken sorular", *(f"- {q}" for q in questions)]
    if sources:
        parts += ["", f"Araştırma kaynağı: {', '.join(sources)} (resmi kaynaktan doğrulaman gerekir)."]
    return "\n".join([*parts, "", "## İstek", _text(request, 1500)]) + "\n"


def build_request(request: str, data: dict[str, Any]) -> str:
    """What the builder receives after approval: the user's words, the agreed pages and the agreed rules."""
    wish = _ASK_RE.sub(" ", request).strip()
    rules = " ".join(f"Kural: {_text(r)}." for r in _items(data, "rules", 10))
    if _text(data.get("kind")) == "backend" or not _screens(data):
        tables = "; ".join(f"{t['name']} ({', '.join(map(str, _items(t, 'fields', 8)))})" for t in _items(data, "data", 4) if isinstance(t, dict) and t.get("name"))
        return f"{wish}\nKaynaklar: {tables}. {rules}".strip()
    return panel_plan.compose(f"{wish} {rules}".strip(), {"title": data.get("title"), "screens": data.get("screens")})


async def _research(request: str) -> tuple[str, list[str]]:
    sources, note = await asyncio.to_thread(wiki_ground.lookup, request[:200], force=True)
    return note, [s["title"] for s in sources[:2]]


async def stream(request: str, ws_dir: Path | None = None, change: str = "") -> AsyncIterator[dict[str, Any]]:
    """Plan (or re-plan with `change`) and save it as a workspace that only holds documents."""
    import workspace_builder as wb

    model = await wb.pick_coder_model(None)
    yield {"type": "status", "message": "Konu araştırılıyor ve mimari çıkarılıyor (henüz kod yazılmayacak)..."}
    note, sources = await _research(request)
    ask = f"İstek: {request}\n" + (f"\nAraştırma notu:\n{note[:3000]}\n" if note else "")
    if change and ws_dir:
        ask += f"\nÖnceki plan:\n{(ws_dir / 'plan.json').read_text(encoding='utf-8')[:4000]}\nİstenen değişiklik: {change}\n"
    data = json_repair.loads_top(await wb._ollama_generate(model, load_prompt("arch_plan.txt"), ask, num_predict=2500, temperature=0.2)) or {}
    if not (_screens(data) or data.get("data")):
        yield {"type": "token", "content": "Plan çıkarılamadı; isteği biraz daha açık yazar mısın?"}
        return
    now = datetime.now(UTC).isoformat()
    if ws_dir is None:
        ws_dir = wb.safe_workspace_dir(wb.make_workspace_id(_text(data.get("title"), 40) or "plan"))
        ws_dir.mkdir(parents=True, exist_ok=True)
        meta = {"id": ws_dir.name, "name": _text(data.get("title"), 50) or "Plan", "project_type": "docs", "description": request[:180],
                "entry_point": "ARCHITECTURE.md", "requested_dirs": [], "model": model, "prompt": request, "created_at": now, "updated_at": now}
    else:
        meta = wb.load_workspace_meta(ws_dir)
    meta["plan_only"] = True
    meta["updated_at"] = now
    text = document(request, data, sources)
    if not emoji_policy.wanted(request + " " + change):
        text = emoji_policy.clean(text)
    (ws_dir / "ARCHITECTURE.md").write_text(text, encoding="utf-8")
    (ws_dir / "plan.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    wb.save_workspace_meta(ws_dir, meta)
    shown = text.split("\n## İstek")[0]
    yield {"type": "token", "content": f"{shown}\n\n---\nUygunsa **onaylıyorum** yaz, projeyi bu plana göre kurayım. Değiştirmek istediğin yeri yazman yeterli.\n"}
    yield {"type": "workspace", "workspace": meta, "tree": wb.build_file_tree(ws_dir)}


def approved(ws_dir: Path) -> str:
    """The build request for an approved plan workspace."""
    import workspace_builder as wb

    meta = wb.load_workspace_meta(ws_dir)
    data = json.loads((ws_dir / "plan.json").read_text(encoding="utf-8"))
    return build_request(str(meta.get("prompt") or meta.get("description") or ""), data)
