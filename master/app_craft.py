"""Games, small apps, animations and 3D scenes written by the model itself, tried in a browser and repaired.

No ready-made game or page is used: the local model writes the whole file, the platform opens and uses it, hands the
faults back, and says honestly what is still wrong.
"""

from __future__ import annotations

import asyncio
import base64
import functools
import os
import re
import shutil
import tempfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import page_patch
from prompt_loader import load_prompt

_GAME_RE = re.compile(r"\boyun\w*|\bgame\b|tetris|yılan|\bsnake\b|satranç|candy\s*crush|şeker\s+patlat|temple\s*run|\bpong\b|flappy|\b2048\b|mayın\s+tarlası|sudoku|parkur|arkanoid|breakout", re.IGNORECASE)
_TURN_RE = re.compile(r"satran|dama\b|\u015feker|candy|e\u015fle|haf\u0131za|2048|xox|tic.?tac|sudoku|may\u0131n|bulmaca|kelime|kart oyun|tavla|okey", re.IGNORECASE)
_SCENE_RE = re.compile(r"\b3 ?boyutlu\b|\b3[- ]?d\b|üç boyutlu|three\.?js|\bwebgl\b", re.IGNORECASE)
_ANIMATION_RE = re.compile(r"animasyon\w*|\banimated\b|\banimation\b|parallax", re.IGNORECASE)
_CALCULATOR_RE = re.compile(r"hesap\s+makine\w*|\bcalculator\b", re.IGNORECASE)
_APP_RE = re.compile(r"kronometre|geri sayım|zamanlayıcı|saat uygulaması|birim\s+(?:çevirici|dönüştürücü)|renk\s+seçici|çizim\s+uygulaması|bilgi\s+yarışması|\bquiz\b|giriş\s+(?:ekranı|sayfası)|login\s+(?:screen|page)", re.IGNORECASE)
# these have their own builders, or are not a page at all
_OTHER_RE = re.compile(r"\bapi\b|servis|backend|arka uç|veritabanı|python|pygame|\bjava\b|c#|unity|terminal|komut satır|ekranlar\s*:|sayfalar\s*:|\.exe\b|\bstl\b|\bcad\b|dxf|3d yazıcı|android|\bapk\b|e-?ticaret|sepet|ödeme", re.IGNORECASE)
_NOT_PRODUCT_RE = re.compile(r"kulüb|kulübü|turnuva|\bblog\b|antrenman|ders programı|takip\s+(?:sitesi|uygulaması)", re.IGNORECASE)
_MODELS = ("qwen3.5:9b", "qwen2.5-coder:7b")  # only models that fit an 8 GB graphics card whole; larger ones stall the machine
REPAIRS = 3
_OUTPUT_TOKENS = 16000
_CONTEXT = 32768
_BLOCK_RE = re.compile(r"```(?:html)?\s*\n([\s\S]*?)```", re.IGNORECASE)
_PAGE_RE = re.compile(r"<!doctype html[\s\S]*</html>", re.IGNORECASE)
_THREE = "three/build/three.min.js"


def kind(prompt: str) -> str:
    """"scene", "game", "calculator", "animation", "app" or "" when another builder should take the request."""
    if len(prompt) > 1500 or _OTHER_RE.search(prompt) or _NOT_PRODUCT_RE.search(prompt):
        return ""
    found = (("calculator", _CALCULATOR_RE), ("game", _GAME_RE), ("scene", _SCENE_RE), ("animation", _ANIMATION_RE), ("app", _APP_RE))
    return next((name for name, rx in found if rx.search(prompt)), "")


def wants(prompt: str) -> bool:
    return bool(kind(prompt))


async def model_for(preferred: str | None = None) -> str:
    import workspace_builder as wb

    chosen = preferred or os.environ.get("CRAFT_MODEL")
    if chosen:
        return chosen
    installed = await _installed()
    return next((name for name in _MODELS if name in installed), await wb.pick_coder_model(None))


async def _installed() -> set[str]:
    import httpx

    import config

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            return {str(m.get("name")) for m in (await client.get(f"{config.OLLAMA_URL}/api/tags")).json().get("models", [])}
    except (httpx.HTTPError, OSError, ValueError):
        return set()


def extract(answer: str) -> str:
    """The page in the model's answer, "" when there is no complete one."""
    for text in [*_BLOCK_RE.findall(answer), answer]:
        if found := _PAGE_RE.search(text):
            return found.group(0) + "\n"
    return ""


async def ask(model: str, system: str, user: str, picture: Path | None = None) -> str:
    import gateway

    asked: dict[str, Any] = {"role": "user", "content": user}
    image = await asyncio.to_thread(lambda: picture.read_bytes() if picture and picture.is_file() else None)
    if image:
        asked["images"] = [base64.b64encode(image).decode("ascii")]
    result = await gateway.default_client.chat([{"role": "system", "content": system}, asked], model=model, profile="code",
                                               num_predict=_OUTPUT_TOKENS, num_ctx=_CONTEXT, timeout_s=1800.0, feature="app_craft", max_retries=0)
    return result.content


def system_for(prompt: str, wanted: str) -> str:
    system = load_prompt("craft_system.txt")
    return system + "\n" + load_prompt("craft_three.txt") if wanted == "scene" or _SCENE_RE.search(prompt) else system


def checked_as(prompt: str, wanted: str) -> str:
    """Chess, candy matching and the like stand still until the player moves; they are not held to "must move"."""
    return "board" if wanted == "game" and _TURN_RE.search(prompt) else wanted


def prepare(ws_dir: Path, prompt: str) -> None:
    """The 3D library beside the page, so it also runs from the ZIP."""
    import asset_vault

    source = asset_vault.source() / _THREE
    if _SCENE_RE.search(prompt) and source.is_file():
        (ws_dir / "vendor" / _THREE).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, ws_dir / "vendor" / _THREE)


def picture_of(ws_dir: Path) -> Path:
    return Path(tempfile.gettempdir()) / f"craft-{ws_dir.name}.png"


def tried(ws_dir: Path, wanted: str) -> list[str] | None:
    import craft_check
    import preview_server

    preview_server.start_preview_server_background()
    picture_of(ws_dir).unlink(missing_ok=True)  # never judge an older attempt's picture
    return craft_check.problems(f"{preview_server.get_preview_origin()}/preview/{ws_dir.name}/index.html", wanted, picture_of(ws_dir))


async def _attempt(ws_dir: Path, answer: str, wanted: str, base: str = "") -> tuple[str, list[str] | None]:
    page = extract(answer) or (page_patch.apply(base, answer) if base else "")
    if not page:
        return "", ["model uygulanabilir bir dosya ya da parça vermedi (yarım kaldı ya da ARA satırları dosyada yok)"]
    (ws_dir / "index.html").write_text(page, encoding="utf-8")
    return page, await asyncio.to_thread(tried, ws_dir, wanted)


async def _seen(ws_dir: Path, prompt: str, looked_for: str, model: str, faults: list[str] | None) -> list[str] | None:
    """A game can run without errors and still not show its player or pieces; the model is asked to look."""
    if faults is None or looked_for not in ("game", "board") or not picture_of(ws_dir).is_file():
        return faults
    said = (await ask(model, load_prompt("craft_look.txt"), f"İstek: {prompt}", picture_of(ws_dir))).strip()
    if not said.upper().startswith("YOK"):
        return faults
    return [*faults, f"ekran görüntüsünde ana nesne görünmüyor: {said.partition(':')[2].strip()[:160]} (nesnenin oluşturulduğunu, konumunu, rengini ve çizildiğini kontrol et)"]


async def _change_request(ws_dir: Path, prompt: str, change: str, looked_for: str, model: str) -> str:
    page = (ws_dir / "index.html").read_text(encoding="utf-8")
    faults = await asyncio.to_thread(tried, ws_dir, looked_for) or []
    faults = await _seen(ws_dir, prompt, looked_for, model, faults) or []
    return (f"İlk istek: {prompt}\nKullanıcının şimdiki isteği: {change}\nTarayıcıda görülen sorunlar: {'; '.join(faults) or 'yok'}\n\n"
            f"Mevcut dosya:\n```html\n{page}```\n\nİsteneni yap, çalışan kısımları koru.\n" + load_prompt("craft_patch.txt"))


async def craft(ws_dir: Path, prompt: str, wanted: str, model: str, change: str = "") -> AsyncIterator[dict[str, Any]]:
    """Status lines, then {"type": "crafted", "problems": [...] or None, "rounds": n}; index.html holds the best attempt."""
    system = system_for(prompt, wanted)
    prepare(ws_dir, prompt)
    yield {"type": "status", "message": f"Yapay zeka yazıyor ({model}). Bu birkaç dakika sürer..."}
    looked_for = checked_as(prompt, wanted)
    first = await _change_request(ws_dir, prompt, change, looked_for, model) if change else prompt
    current = (ws_dir / "index.html").read_text(encoding="utf-8") if change else ""
    best, faults = await _attempt(ws_dir, await ask(model, system, first), looked_for, current)
    faults = await _seen(ws_dir, prompt, looked_for, model, faults)
    rounds = 1
    while faults and rounds <= REPAIRS:
        yield {"type": "status", "message": f"Tarayıcıda denendi, sorun bulundu ({'; '.join(faults)[:200]}). Model düzeltiyor..."}
        again = f"İstek: {prompt}\n\nBu dosya tarayıcıda denendi ve şu sorunlar bulundu:\n- " + "\n- ".join(faults) + (
            f"\n\nDosya:\n```html\n{best}```\n\nSorunların nedenini bul.\n" + load_prompt("craft_patch.txt") if best else "\n\nDosyayı baştan, daha kısa ve eksiksiz yaz.")
        page, found = await _attempt(ws_dir, await ask(model, system, again), looked_for, best)
        found = await _seen(ws_dir, prompt, looked_for, model, found) if page else found
        rounds += 1
        if page and (not best or len(found or []) <= len(faults)):
            best, faults = page, found
    if best and faults == [] and looked_for not in ("game", "board"):
        yield {"type": "status", "message": "İlk denetimler geçti. Model kendi kodunu eksiklere karşı gözden geçiriyor..."}
        page, found = await _attempt(ws_dir, await ask(model, system + "\n" + load_prompt("craft_review.txt"), f"İstek: {prompt}\n\n```html\n{best}```", picture_of(ws_dir)), looked_for)
        rounds += 1
        if page and found == [] and len(page) > 0.7 * len(best):
            best = page
    if best:
        (ws_dir / "index.html").write_text(best, encoding="utf-8")
    yield {"type": "crafted", "problems": faults if best else faults or ["dosya üretilemedi"], "rounds": rounds, "written": bool(best)}


def verdict(result: dict[str, Any], model: str) -> list[str]:
    faults = result["problems"]
    if not result["written"]:
        state = "Teslim durumu: ÇALIŞMIYOR. Model tam bir dosya üretemedi; isteği sadeleştirip tekrar dene."
    elif faults is None:
        state = "Teslim durumu: DENENEMEDİ (tarayıcı yok); çalıştığını söyleyemem."
    elif faults:
        state = "Teslim durumu: EKSİK. Tarayıcıda şu sorunlar kaldı: " + "; ".join(faults)[:500] + ". `düzelt` yazarsan yeniden denerim."
    else:
        state = "Teslim durumu: DENENDİ. Tarayıcıda hatasız açıldı, çizdi ve girişlere tepki verdi."
    return [state, f"Not: bunu yapay zeka yazdı ({model}), hazır şablon kullanılmadı; {result['rounds']} tur sürdü. Kuralların her ayrıntısı otomatik denenemez, kendin de oyna/dene."]


async def stream_generate(prompt: str, model_override: str | None = None) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    wanted = kind(prompt) or "app"
    model = await model_for(model_override)
    title = " ".join(re.findall(r"\w+", prompt)[:4]).capitalize() or "Uygulama"
    ws_id = wb.make_workspace_id(title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": title, "project_type": "game" if wanted == "game" else "web", "description": prompt[:180], "entry_point": "index.html",
            "requested_dirs": [], "crafted": True, "model": model, "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "plan", "workspace": meta, "files": [{"path": "index.html", "purpose": "tüm uygulama"}]}
    result: dict[str, Any] = {}
    async for event in craft(ws_dir, prompt, wanted, model):
        if event["type"] == "crafted":
            result = event
        else:
            yield event
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": verdict(result, model)}


async def stream_change(ws_dir: Path, instruction: str, model_override: str | None) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    meta = wb.load_workspace_meta(ws_dir)
    model = await model_for(model_override)
    prompt = meta.get("prompt") or meta.get("description", "")
    wb.create_snapshot(ws_dir, f"önce: {instruction[:60]}")
    result: dict[str, Any] = {}
    async for event in craft(ws_dir, prompt, kind(prompt) or "app", model, change=instruction):
        if event["type"] == "crafted":
            result = event
        else:
            yield event
    wb.create_snapshot(ws_dir, instruction[:60])
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": verdict(result, model)}


def takes_over(iterate: Any) -> Any:
    """Changes to a page the model wrote whole are made and tried the same way it was made."""
    @functools.wraps(iterate)
    async def routed(ws_id: str, instruction: str, model_override: str | None = None) -> AsyncIterator[dict[str, Any]]:
        import security_scan
        import workspace_builder as wb

        ws_dir = wb.safe_workspace_dir(ws_id)
        mine = ws_dir.is_dir() and wb.load_workspace_meta(ws_dir).get("crafted") and (ws_dir / "index.html").is_file()
        events = stream_change(ws_dir, security_scan.redact(instruction), model_override) if mine else iterate(ws_id, instruction, model_override)
        async for event in events:
            yield event

    return routed
