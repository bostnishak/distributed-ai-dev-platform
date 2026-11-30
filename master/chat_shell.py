"""The chat side of terminal work: what counts as asking for it, in which folder, and the yes/no that follows."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path

import config
import host_shell

_TYPED_RE = re.compile(r"^\s*(?:(?:komut|bunu|şunu)\s+çalıştır|bilgisayar(?:da|ımda))\s*:\s*(?P<command>\S.*)$|^\s*(?P<direct>(?:git\s+(?:status|log|add|commit|push|pull|branch|switch|checkout|merge|diff|show|stash|tag|remote|fetch|clone|init|reset|revert|rebase|config|clean|restore|rm|mv|blame|shortlog|describe)\b"
    r"|gh\s+(?:repo|run|pr|issue|auth|release|workflow|api|gist|config)\b|(?:dir|ls|tree|pwd)\b|pip\s+(?:list|freeze|install)\b|npm\s+(?:install|run|test|ls|ci)\b|(?:python|node)\s+[\w./-]+\.(?:py|js)\b)(?:\s.*)?)$"
    r"|^\s*terminal(?:de|den)\s+(?P<spoken>.+?)\s+çalıştır\w*\s*$", re.IGNORECASE)
_ASKED_RE = re.compile(
    r"^\s*(?:sen\s+yap|bunu\s+sen\s+yap|terminal(?:den|de)?\s+sen\s+yap)\s*[:,]\s*\S"
    r"|terminal\w*\s+(?:\S+\s+){0,8}?sen\s+(?:yap|hallet|çalıştır)\w*"
    r"|\b(?:git\s+(?:ile\s+)?)?(?:dal|branch)\w*\s+(?:\S+\s+){0,3}?(?:aç|oluştur|geç|birleştir|sil|listele|göster)\w*"
    r"|\b(?:commit|git)\s+(?:geçmiş\w*|log\w*|durum\w*|fark\w*)|\bson\s+commit(?:['\u2019]\w+|\w*)\s+(?:\S+\s+){0,3}?geri\s+al\w*|\bgit\s+(?:pull|çek)\w*",
    re.IGNORECASE,
)
_YES_RE = re.compile(r"^\s*(?:evet|onaylıyorum|onayla|çalıştır|tamam çalıştır)\s*[.!]?\s*$", re.IGNORECASE)
_LEFT_OVER = re.compile(r"Çalıştırmamı istiyorsan|komutlara çeviremedim|çıkış kodu|bekleyen bir komut yok")
_NO_RE = re.compile(r"^\s*(?:hayır|vazgeç|iptal|çalıştırma)\s*[.!]?\s*$", re.IGNORECASE)


_JOB_RE = re.compile(r"^\s*(?:komut(?:un)?\s+durumu|komutu\s+(?:durdur|iptal et|kes))\s*[.!?]?\s*$", re.IGNORECASE)


def kind_of(prompt: str, key: str, last_answer: str = "") -> str:
    """"yes"/"no" to a waiting command, "nothing" when it is gone, "typed" or "asked" for new work, "" for anything else."""
    if _JOB_RE.match(prompt):
        return "job"
    if host_shell.waiting(key) and (_YES_RE.match(prompt) or _NO_RE.match(prompt)):
        return "yes" if _YES_RE.match(prompt) else "no"
    if (_YES_RE.match(prompt) or _NO_RE.match(prompt)) and _LEFT_OVER.search(last_answer):
        return "nothing"  # a yes to a command that is no longer waiting must not reach the chat model, which would play along
    if len(prompt) > 600 or "\n" in prompt.strip():
        return ""
    if _TYPED_RE.match(prompt):
        return "typed"
    return "asked" if _ASKED_RE.search(prompt) else ""


def folder(ws_dir: Path | None) -> Path:
    """The conversation's project, or a folder of its own for work that belongs to none."""
    if ws_dir is not None:
        return ws_dir
    path = Path(config.DB_PATH).resolve().parent / "terminal"
    path.mkdir(parents=True, exist_ok=True)
    return path


async def _plan(prompt: str, cwd: Path) -> str:
    import panel_builder
    import workspace_builder as wb

    model = await wb.pick_coder_model(panel_builder.MODEL)
    return await wb._ollama_generate(model, host_shell.instruction(cwd), prompt, num_predict=400, temperature=0.0)


async def answer(kind: str, prompt: str, key: str, cwd: Path) -> AsyncIterator[str]:
    try:
        if kind == "job":
            yield await asyncio.to_thread(host_shell.job, key, stop="durumu" not in prompt.lower())
        elif kind == "nothing":
            yield "Çalışmayı bekleyen bir komut yok; hiçbir şey çalıştırmadım. İsteğini yeniden yaz."
        elif kind in ("yes", "no"):
            yield await asyncio.to_thread(host_shell.answer, key, cwd, yes=kind == "yes")
        elif kind == "typed":
            found = _TYPED_RE.match(prompt)
            command = (found["command"] or found["direct"] or found["spoken"]).strip().strip("`")
            command = re.sub(r"\s+(?:yap|çalıştır)\w*$", "", command)
            yield await asyncio.to_thread(host_shell.typed, key, command, cwd)
        else:
            yield "Komutları hazırlıyorum...\n\n"
            raw = await _plan(prompt, cwd)
            yield await asyncio.to_thread(host_shell.propose, key, raw, cwd)
    except (OSError, ValueError) as exc:
        yield f"Yapılamadı: {exc}"
