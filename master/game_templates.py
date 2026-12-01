"""Classic games the platform ships tested: a local model spent ten minutes on a snake game that did not start.

The same request gets a working game in a second; what was asked beyond the template is said, so that it can be added.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from prompt_loader import load_prompt

_SNAKE_RE = re.compile(r"yılan\s+oyunu|\bsnake\b(?:\s+(?:game|oyunu))?", re.IGNORECASE)
_ELSE_RE = re.compile(r"python|pygame|\bjava\b|c#|unity|masaüstü|\.exe\b|terminal|komut satır|çok oyunculu|multiplayer|\b3 ?boyutlu|\b3d\b", re.IGNORECASE)


_RACE_RE = re.compile(r"(?:araba|otomobil)\s+yarış\w*|yarış\s+oyunu|\b(?:car|racing)\s+game\b", re.IGNORECASE)
_THREE_D_RE = re.compile(r"\b3 ?boyutlu\b|\b3[- ]?d\b|üç boyutlu", re.IGNORECASE)
_NATIVE_RE = re.compile(r"python|pygame|\bjava\b|c#|unity|masaüstü|\.exe\b|terminal|komut satır|çok oyunculu|multiplayer", re.IGNORECASE)
_CHESS_RE = re.compile(r"satranç\s+(?:oyunu|oyna\w*|oluştur\w*|yap\b|kur\b|istiyorum)|oyna\w*(?:\W+\w+){0,3}?\W+satranç\b|\bchess\s+game\b", re.IGNORECASE)
_MATCH_RE = re.compile(r"candy\s*crush|şeker\s+patlat\w*|\bmatch[- ]?3\b|üçlü\s+eşleştirme", re.IGNORECASE)
_RUNNER_RE = re.compile(r"temple\s*run|subway\s*surf\w*|koşu\s+oyunu|parkur\w*(?:\W+\w+){0,3}?\W+oyun|koşan\s+(?:\w+\s+){0,2}(?:adam|karakter|çocuk)\w*|endless\s+runner|\brunner\s+game\b", re.IGNORECASE)
# a request about chess or running that is not a game to play
_NOT_GAME_RE = re.compile(r"\bsite\w*|kulüb|kulübü|turnuva|takip|antrenman|program[ıi]\b|ders|blog|mağaza", re.IGNORECASE)
_SHARED_CSS = "game_snake.css.txt"
# (page, scripts as (file, prompt), project title, files copied from the vault, what it does)
_GAMES = {
    "snake": ("game_snake.html.txt", (("game.js", "game_snake.js.txt"),), "Yılan Oyunu", (),
              "skor, en yüksek skor, her yemde hızlanma, duraklatma, yeniden başlatma, klavye ve dokunmatik düğmeler"),
    "race": ("game_race.html.txt", (("game.js", "game_race.js.txt"),), "3B Araba Yarışı", ("three/build/three.min.js",),
             "three.js ile 3 boyutlu yol, trafik, çarpışma, giderek artan hız, skor ve en yüksek skor, duraklatma, klavye ve dokunmatik düğmeler"),
    "chess": ("game_chess.html.txt", (("rules.js", "game_chess_rules.js.txt"), ("game.js", "game_chess.js.txt")), "Satranç", (),
              "bilgisayara karşı (kolay, orta, zor) ya da aynı ekranda iki kişi; rok, geçerken alma, terfi, şah mat, pat, geri alma. Ayrı cihazlardan oynama yok"),
    "match": ("game_match3.html.txt", (("game.js", "game_match3.js.txt"),), "Şeker Patlatma", (),
              "üç bölüm, her bölümde hedef puan ve hamle sınırı, zincirleme patlama, ipucu"),
    "runner": ("game_runner.html.txt", (("game.js", "game_runner.js.txt"),), "Parkur Koşusu", (),
               "yandan görünüm (2 boyutlu), yerdeki engelden zıplama, yukarıdaki engelin altından eğilme, giderek artan hız, skor ve en yüksek skor, duraklatma"),
}


def which(prompt: str) -> str:
    """The name of the shipped game that answers the request, "" when none does."""
    if len(prompt) > 500 or _NATIVE_RE.search(prompt.replace("çok oyunculu", "") if _CHESS_RE.search(prompt) else prompt):
        return ""
    if _THREE_D_RE.search(prompt):
        return "race" if _RACE_RE.search(prompt) else ""
    if _SNAKE_RE.search(prompt) and not _ELSE_RE.search(prompt):
        return "snake"
    if _NOT_GAME_RE.search(prompt):
        return ""
    return next((name for name, rx in (("chess", _CHESS_RE), ("match", _MATCH_RE), ("runner", _RUNNER_RE)) if rx.search(prompt)), "")


def enabled() -> bool:
    """Off unless asked for: games are written by the model itself (app_craft), so that what it can do is what is seen."""
    return os.environ.get("GAME_TEMPLATES", "").lower() == "on"


def wants(prompt: str) -> bool:
    return bool(which(prompt))


_STEP_RE = re.compile(r"const STEP_MS = (\d+);")
_FIRST_RE = re.compile(r"const FIRST_MS = (\d+);")


def revise(ws_dir: Path, prompt: str) -> str:
    """What was changed for a request about the speed or the pause of the shipped snake game; "" for anything else."""
    path = ws_dir / "game.js"
    code = path.read_text(encoding="utf-8") if path.is_file() else ""
    step, first = _STEP_RE.search(code), _FIRST_RE.search(code)
    wants_speed = re.search(r"hızlan|hızlı|yavaş|\bhız", prompt, re.IGNORECASE)
    if not (step and first and (wants_speed or re.search(r"duraklat", prompt, re.IGNORECASE))):
        return ""
    if re.search(r"skor|renk|boyut|duvar|ses|engel|tema|düğme ekle", prompt, re.IGNORECASE):
        return ""  # more than speed and pause: the model's turn
    said = []
    if wants_speed and re.search(r"yavaş", prompt, re.IGNORECASE):
        code = _FIRST_RE.sub(f"const FIRST_MS = {min(int(first.group(1)) + 40, 300)};", code)
        said.append("Oyun artık daha yavaş başlıyor.")
    elif wants_speed:
        code = _STEP_RE.sub(f"const STEP_MS = {min(int(step.group(1)) + 4, 20)};", code)
        said.append(f"Her yemde hızlanma artırıldı (adım başına {step.group(1)} ms yerine {min(int(step.group(1)) + 4, 20)} ms).")
    if re.search(r"duraklat", prompt, re.IGNORECASE):
        said.append("Duraklatma zaten var: Boşluk ya da P tuşu ve \"Duraklat\" düğmesi.")
    path.write_text(code, encoding="utf-8")
    return " ".join(said)


async def stream_generate(prompt: str) -> AsyncIterator[dict[str, Any]]:
    import asset_vault
    import done_gate
    import workspace_builder as wb

    page, scripts, title, vendored, features = _GAMES[which(prompt) or "snake"]
    ws_id = wb.make_workspace_id(title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": title, "project_type": "game", "description": prompt[:180], "entry_point": "index.html",
            "requested_dirs": [], "model": "platform-sablonu", "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    sources = (("index.html", page), *scripts, ("styles.css", _SHARED_CSS))
    files = [{"path": name, "purpose": "oyun"} for name, _ in sources]
    yield {"type": "plan", "workspace": meta, "files": files}
    for name, source in sources:
        (ws_dir / name).write_text(load_prompt(source) + "\n", encoding="utf-8")
    for part in vendored:
        target = ws_dir / "vendor" / part
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(asset_vault.source() / part, target)
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    warnings = [f"Not: oyunu model yazmadı; platformun sınanmış oyunu kondu: {features}. Başka bir özellik ya da görünüm istersen yaz, bu oyunun üstüne ekleyeyim."]
    done = {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}
    yield await done_gate.apply(ws_dir, done)
