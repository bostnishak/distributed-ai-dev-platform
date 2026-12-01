"""'Fix this / make the buttons blue' typed in the chat edits the project built earlier in the same conversation.

Without this the message either started a brand new project or got a text answer, and the built app never changed.
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
from typing import Any

import httpx
from fastapi.responses import StreamingResponse

import android_apk
import assistant_cad_cnc as cad
import capability
import change_words
import chat_actions
import chat_stream
import checkpoint
import device_app
import exam_calc
import file_app
import game_templates
import github_flow
import host_gate
import panel_revise
import phrasing
import service_revise
import service_run
import spec_contract
import tier0_edit

_MAX_CHARS = 1500
_CHANGE_RE = re.compile(
    r"\b(?:düzelt\w*|duzelt\w*|değiştir\w*|degistir\w*|geliştir\w*|gelistir\w*|güncelle\w*|guncelle\w*|düzenle\w*|duzenle\w*|"
    r"ekle|ekleyin|kaldır\w*|kaldir\w*|büyüt\w*|küçült\w*|çalışmıyor\w*|calismiyor\w*|olmamış|olmadı|beğenmedim|bozuk|hatalı|"
    r"fix|change|add|remove|update|improve|broken|doesn't work|not working)\b",
    re.IGNORECASE,
)
_UI_RE = re.compile(r"\b(?:buton|düğme|renk|rengi|sayfa|başlık|font|yazı|panel|menü|form|liste|kart|arka ?plan|tema|tasarım|button|colou?r|page|header|layout)\w*", re.IGNORECASE)
_MAKE_RE = re.compile(r"\b(?:yap|olsun|yapalım|make|should)\b", re.IGNORECASE)
_IN_PROJECT_RE = re.compile(r"^\s*(?:bu )?(?:projede|projeye|projeden|uygulamada|uygulamaya|sitede|siteye)\b", re.IGNORECASE)
_NOT_EDIT_RE = re.compile(
    r"\?\s*$|\b(?:nedir|neden|nasıl|nasil|açıkla|what|why|how|explain|yeni (?:bir )?(?:proje|uygulama|site|oyun)|başka bir|sıfırdan|new (?:app|project|site)|pdf|word|excel|sunum)\b",
    re.IGNORECASE,
)


def is_revision(prompt: str) -> bool:
    if len(prompt) > _MAX_CHARS or _NOT_EDIT_RE.search(prompt):
        return False
    if _IN_PROJECT_RE.match(prompt) or (_UI_RE.search(prompt) and panel_revise.is_complaint(prompt)):
        return True
    return bool(change_words.wants_change(prompt) or tier0_edit.parse(prompt) or tier0_edit._LINT_RE.match(prompt) or _CHANGE_RE.search(prompt) or (_UI_RE.search(prompt) and _MAKE_RE.search(prompt)))


def last_workspace_id(history: str) -> str:
    """Id of the project last shown in this conversation, however many messages ago."""
    try:
        items = json.loads(history or "[]")
    except (json.JSONDecodeError, TypeError):
        return ""
    for item in reversed(items if isinstance(items, list) else []):
        box: Any = item.get("workspace") if isinstance(item, dict) else None
        if isinstance(box, dict):
            meta = box.get("workspace") if isinstance(box.get("workspace"), dict) else box
            return str(meta.get("id") or "")
    return ""


def _specialised(ws_id: str, ws_dir, prompt: str) -> StreamingResponse | None:
    """Projects with their own way of being changed: exam calculators, file apps and backend services."""
    if _APK_RE.search(prompt) and (ws_dir / "index.html").is_file():
        return chat_stream.reply(_apk_stream(ws_dir), "android-paketi", "proje")
    if (ws_dir / "game.js").is_file() and (said := game_templates.revise(ws_dir, prompt)):
        return chat_stream.reply(_say(f"**Değişiklik uygulandı.** {said}\n\nÖnizlemeden dene.\n"), "oyun-ayari", "proje")
    if reply := service_revise.no_other_language(ws_dir, prompt):
        return chat_stream.reply(_say(reply), "dil", "proje")
    if (ws_dir / "exam.json").is_file() and (is_revision(prompt) or panel_revise.is_complaint(prompt) or re.search(r"\d+\s*soru|yanlış", prompt)):
        return chat_stream.reply(_exam_stream(ws_id, ws_dir, prompt.strip()), "sinav-hesap", "proje")
    if (ws_dir / "processor.py").is_file() and (ws_dir / "check.py").is_file() and (is_revision(prompt) or panel_revise.is_complaint(prompt)) and not tier0_edit.parse(prompt):
        return chat_stream.reply(_file_stream(ws_id, ws_dir, prompt.strip()), "dosya-uygulamasi", "proje")
    if kind := service_revise.kind_of(ws_dir, prompt):
        return service_revise.stream(ws_dir, kind, prompt.strip())
    return None


def _cannot_write(prompt: str, has_file: bool) -> StreamingResponse | None:
    """A build in a language the platform has no way to write is refused, never swapped for another."""
    other = service_run.unsupported_language(prompt)
    why = service_run.refusal(other) if other else capability.refusal(prompt)
    if has_file or not why or not cad.is_project_build_request(prompt, None):
        return None
    return chat_stream.reply(_say(why), "yapilamaz", "proje")


def fastpath(prompt: str, history: str, has_file: bool) -> StreamingResponse | None:
    if (action := chat_actions.fastpath(prompt, history, has_file) or _cannot_write(prompt, has_file)) is not None:
        return action  # run, push, database, plan...: not a change to the code
    if not has_file and (resumed := checkpoint.fastpath(prompt, history)) is not None:
        return resumed
    ws_id = "" if has_file else last_workspace_id(history)
    if not ws_id:
        return None
    import workspace_builder as wb

    try:
        ws_dir = wb.safe_workspace_dir(ws_id)
        if not ws_dir.is_dir():
            return None
        panel = panel_revise.is_panel(ws_dir)
    except (ValueError, OSError):
        return None
    if only_talk(prompt):
        return None  # a question or a remembered sentence is answered, never turned into a change
    if (special := _specialised(ws_id, ws_dir, prompt)) is not None:
        return special
    if panel and panel_revise.is_complaint(prompt) and not tier0_edit.parse(prompt):
        return StreamingResponse(_panel_stream(ws_id, prompt.strip()), media_type="text/event-stream")
    if not is_revision(prompt):
        return None
    return StreamingResponse(_stream(ws_id, prompt), media_type="text/event-stream")


# what is wrong with the app: such a question ("neden çalışmıyor?") does ask for a fix
_BROKEN_RE = re.compile(r"çalışmıyor|çalışmadı|görünmüyor|gelmiyor|açılmıyor|bozuk|hata|yanlış|kayıyor|taşıyor|kaydetmiyor|boş")


def only_talk(prompt: str) -> bool:
    """Asked about, refused or quoted: nothing in the project is to change."""
    low = phrasing.folded(prompt)
    if phrasing.reports(low) and not phrasing.describes_a_screen(low):
        return True
    return phrasing.asks(low) and not _BROKEN_RE.search(low)


_APK_RE = re.compile(r"\bapk\b|android (?:paketi|uygulaması(?:na)?)\s*(?:çevir|yap|ver|olarak)", re.IGNORECASE)


async def _apk_stream(ws_dir):
    import workspace_builder as wb

    yield "Android paketi derleniyor...\n\n"
    said = await asyncio.to_thread(android_apk.note, ws_dir, str(wb.load_workspace_meta(ws_dir).get("name") or "Uygulama"))
    yield said.removeprefix("Not: ") + "\n"


async def _say(text: str):
    yield text


async def _exam_stream(ws_id: str, ws_dir, prompt: str):
    import assistant_stream_fastpaths as fp
    import workspace_builder as wb

    yield await exam_calc.revise(ws_dir, prompt)
    yield await asyncio.to_thread(_commit_note, ws_id, prompt)
    yield fp._attach_workspace_flags(wb, wb.load_workspace_meta(ws_dir), wb.build_file_tree(ws_dir))


async def _file_stream(ws_id: str, ws_dir, prompt: str):
    import assistant_stream_fastpaths as fp
    import workspace_builder as wb

    yield "İşleme kodu değiştiriliyor ve örnek dosyayla deneniyor...\n\n"
    yield await file_app.revise(ws_dir, prompt)
    yield await asyncio.to_thread(_commit_note, ws_id, prompt)
    yield fp._attach_workspace_flags(wb, wb.load_workspace_meta(ws_dir), wb.build_file_tree(ws_dir))


async def _panel_stream(ws_id: str, prompt: str):
    """A multi-screen app: the screens concerned are rewritten and checked, and the answer says what happened."""
    import assistant_stream_fastpaths as fp
    import workspace_builder as wb

    yield fp.sse_event({"type": "token", "content": "Mevcut projede istediğin değişiklik yapılıyor...\n"})
    try:
        async for evt in panel_revise.stream(ws_id, prompt):
            if evt["type"] == "status":
                yield fp.sse_event({"type": "token", "content": f"\n{evt['message']}\n"})
                continue
            verdict = "Değişiklik uygulandı" if evt["applied"] else "Değişiklik UYGULANAMADI"
            if evt["applied"]:
                yield fp.sse_event({"type": "token", "content": await asyncio.to_thread(_commit_note, ws_id, prompt)})
            yield fp.sse_event({"type": "token", "content": "\n" + "".join(f"- {line}\n" for line in evt["lines"]) + f"\n**{verdict}.** Önizlemeden bak; beğenmediğin yeri söylemen yeterli.\n"})
            yield fp.sse_event(fp._attach_workspace_flags(wb, evt["workspace"], evt["tree"]))
        yield fp.sse_event({"type": "done", "model": "panel-revizyon", "task_type": "proje"})
    except (httpx.HTTPError, subprocess.SubprocessError, OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        yield fp.sse_event({"type": "error", "content": str(exc)})


def _commit_note(ws_id: str, prompt: str) -> str:
    """The change recorded in the project's Git repository (and sent, when the user turned that on)."""
    import workspace_builder as wb

    ws_dir = wb.safe_workspace_dir(ws_id)
    note = github_flow.after_change(ws_dir, prompt, push=bool(wb.load_workspace_meta(ws_dir).get("git_auto")) and host_gate.OPERATOR.get())
    return f"\n{note}\n" if note else ""


def _page_errors(ws_id: str, prompt: str) -> list[str]:
    """What the browser gate still finds wrong with the page (empty when it passes or cannot run here)."""
    import workspace_builder as wb
    import workspace_checks
    import workspace_docker
    import workspace_web

    ws_dir = wb.safe_workspace_dir(ws_id)
    wanted = spec_contract.extract(prompt)
    absent = spec_contract.missing(ws_dir, {"colors": wanted["colors"][-1:], "labels": [], "sizes": []})
    gaps = [f"İstenen renk dosyalarda yok: {absent[0]}"] if absent else []
    if broken := workspace_checks.static_problem(ws_dir):
        gaps.insert(0, broken[1][:220])
    if not workspace_web.has_page(ws_dir) or not workspace_docker.available():
        return gaps
    return gaps + [str(e)[:220] for e in (workspace_web.probe(ws_dir) or {}).get("errors", [])]


def _test_errors(ws_id: str, changed: list[str]) -> list[str]:
    """Run only the project tests that depend on the edited files."""
    import repo_map
    import workspace_builder as wb
    import workspace_docker
    import workspace_requirements

    ws_dir = wb.safe_workspace_dir(ws_id)
    if broken := service_revise.check(ws_dir):
        return broken
    if (ws_dir / "devices.js").is_file() and (failed := device_app.check(ws_dir)):
        return [f"Kamera/ses denemesi başarısız: {failed[:200]} (istersen `geri al` yaz)"]
    only = repo_map.affected_tests(ws_dir, changed)
    if not only or not workspace_docker.available():
        return []
    log = workspace_docker.test_log(ws_dir, workspace_requirements.declared_packages(ws_dir), tuple(only))
    return [f"Etkilenen testler başarısız ({', '.join(only)}): {log.splitlines()[-1][:160]}"] if log else []


async def _stream(ws_id: str, prompt: str):
    import assistant_stream_fastpaths as fp
    import workspace_builder as wb

    yield fp.sse_event({"type": "token", "content": "Mevcut projede istediğin değişiklik yapılıyor...\n"})
    try:
        if quick := await asyncio.to_thread(tier0_edit.apply, wb.safe_workspace_dir(ws_id), prompt):
            yield fp.sse_event({"type": "token", "content": f"Model çağrılmadan birebir uygulandı: {', '.join(quick)}\n"})
            meta = wb.load_workspace_meta(wb.safe_workspace_dir(ws_id))
            yield fp.sse_event(fp._attach_workspace_flags(wb, meta, wb.build_file_tree(wb.safe_workspace_dir(ws_id))))
            yield fp.sse_event({"type": "done", "model": "tier0", "task_type": "proje"})
            return
        changed: list[str] = []
        async for evt in wb.stream_iterate_project(ws_id, prompt.strip()):
            if evt["type"] == "file_done":
                changed.append(evt["path"])
                yield fp.sse_event({"type": "token", "content": f"- `{evt['path']}` güncellendi\n"})
            elif evt["type"] == "done":
                yield fp.sse_event({"type": "token", "content": "\nDeğişiklik tarayıcı ortamında test ediliyor...\n"})
                broken = await asyncio.to_thread(_page_errors, ws_id, prompt) + await asyncio.to_thread(_test_errors, ws_id, changed)
                warnings = [*broken, *(str(w) for w in evt.get("warnings") or [])]
                note = "\n".join(f"> {w}" for w in warnings[:3])
                verdict = "Değişiklik yazıldı ama TEST GEÇMEDİ" if broken else "Değişiklik uygulandı"
                if not broken:
                    note += await asyncio.to_thread(_commit_note, ws_id, prompt)
                yield fp.sse_event({"type": "token", "content": f"\n{verdict} ({len(changed)} dosya). Önizlemeden kontrol et.\n{note}\n"})
                flagged = fp._attach_workspace_flags(wb, evt["workspace"], evt["tree"])
                yield fp.sse_event(flagged)
        yield fp.sse_event({"type": "done", "model": "proje-revizyon", "task_type": "proje"})
    except (httpx.HTTPError, subprocess.SubprocessError, OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        yield fp.sse_event({"type": "error", "content": str(exc)})
