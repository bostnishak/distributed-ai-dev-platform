"""The chat as the project's control panel: run it, stop it, open it to the network, run a command, send it to GitHub,
add a database or a package, check Docker and Ollama, plan before building.

Only the user's own short message triggers these; nothing the model writes is executed as a command. Whatever touches
the computer needs a request from its owner (host_gate).
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

from fastapi.responses import StreamingResponse

import arch_plan
import chat_intent
import chat_report
import chat_shell
import chat_stream
import ci_flow
import deploy_flow
import github_flow
import host_gate
import machine
import project_check
import project_run
import project_server
import web_database

_MAX = 300
_OWNER_ONLY = "Bu komut yalnız sunucunun çalıştığı bilgisayardan (ya da yönetici oturumuyla) verilebilir."
_OBJECT = r"(?:projeyi|uygulamayı|siteyi|servisi|sunucuyu|bunu|oyunu|programı)"
_PATTERNS: tuple[tuple[str, str], ...] = (
    ("deploy", r"sunucu(?:ya|ma|muza|na)\s+(?:\S+\s+){0,2}?(?:dağıt|yükle|kur|gönder|deploy)\w*|^\s*deploy\b"),
    ("ci_run", r"(?:pipeline|boru hattı\w*|ci(?:\s*/\s*cd)?)\w*\s+(?:\S+\s+){0,2}?(?:çalıştır|koş|dene)\w*"),
    ("ci_status", r"(?:pipeline|boru hattı\w*|ci(?:\s*/\s*cd)?|actions)\w*\s+(?:durum\w*|sonuc\w*|sonuç\w*|ne oldu|geçti mi)"),
    ("ci_add", r"(?:ci\s*/\s*cd|cicd|\bci\b|pipeline|boru hattı|github actions|docker\s*file|dockerfile|docker dosya\w*|dağıtım)\w*[^.]{0,40}?(?:ekle|kur|yaz|oluştur|hazırla|yönet)\w*"),
    ("smoke", rf"{_OBJECT}\s+(?:\S+\s+){{0,2}}?test\s*et\w*|çalışıyor mu\s+(?:diye\s+)?(?:bak|test|kontrol)\w*|(?:docker\w*\s+(?:ortamında\s+)?)(?:\S+\s+){{0,3}}?(?:çalıştır|test|kontrol)\w*"),
    ("db_status", r"(?:veri\s?tabanı\w*|veritabani\w*|database)\s+(?:\S+\s+){0,2}?(?:durum\w*|kontrol|sağlıklı|göster|incele)\w*|veriler\w*\s+(?:sql\w*\s+)?(?:işleniyor|yazılıyor|kaydediliyor)\s*mu"),
    ("sql", r"^\s*sql\s*:\s*\S"),
    ("create_repo", r"(?:github\w*\s+)?(?:depo\w*|repo\w*)\s+(?:aç|oluştur)\w*|herkese açık depo aç"),
    ("guide", r"github\w*\s+.*(?:nasıl|bağla\w*|bağlantı)|(?:nasıl)\s+.*github"),
    ("auto_on", r"otomatik\s+(?:olarak\s+)?(?:github\w*\s+)?(?:gönder|push|at)\w*(?!.*kapat)|otomatik (?:gönderim|push) (?:aç|açık)"),
    ("auto_off", r"otomatik\s+(?:gönderim\w*|push\w*|göndermeyi)\s+(?:kapat|durdur|kapalı)"),
    ("publish", r"github\w*(?:['\u2019]?\w+)?\s+(?:\S+\s+){0,3}?(?:at|gönder|yükle|koy|push\w*|paylaş|yolla)\w*\b|\bgit\s+push\b|commit\s*(?:ve\s+)?push|github deposu\s*:"),
    ("commit", r"^(?:\S+\s+){0,3}?commit\s*(?:at|yap|le|et)\w*"),
    ("package", r"(?:paket|kütüphane)\s+(?:kur|yükle|ekle)\w*\s*:?\s*[A-Za-z0-9_.\-\[\]]+\s*$"),
    ("database", r"(?:veri\s?tabanı\w*|veritabani\w*|database|sqlite|postgres\w*|mysql|\bsql)\s+(?:\S+\s+){0,2}?(?:ekle|bağla|kur|olsun|kullan|işle|kaydet|sakla|tut)\w*|veriler\s+(?:kalıcı|sunucuda|veritabanında)\s+\w+"),
    ("command", r"^\s*(?:terminal(?:de)?|komut)\s*:\s*\S|^\s*\$\s+\S"),
    ("lan", r"telefon\w*[^.?!]{0,40}?(?:link|gör|aç|bak)\w*|ağa\s+aç\w*|ip\s+adres\w*\s*(?:ver|ile|le)\w*|(?:telefon\w*|aynı ağ\w*)\s*(?:dan|daki)?\s+(?:\S+\s+){0,2}?(?:aç|eriş|gir|bak)\w*"),
    ("stop", rf"{_OBJECT}\s+(?:durdur|kapat)\w*"),
    ("logs", r"(?:sunucu\s+)?(?:günlüğ\w*|günlük\w*|logları?|log kayıtlarını)\s+(?:göster|ver|getir)\w*"),
    ("run", rf"{_OBJECT}\s+(?:\S+\s+){{0,3}}?(?:çalıştır|ayağa kaldır|başlat|yayına al)\w*|\bayağa kaldır\w*|(?:localhost|local|yerel)\s*\S*\s+(?:\S+\s+){{0,3}}?(?:link|aç|çalıştır|ver)\w*|link\s+ver\w*"),
    ("open_docker", r"docker\w*(?:['\u2019]\w+)?\s+(?:aç|başlat)\w*"),
    ("open_ollama", r"ollama\w*(?:['\u2019]\w+)?\s+(?:aç|başlat)\w*"),
    ("status", r"(?:docker|ollama|sistem|bilgisayar)\w*\s+(?:durumu|açık mı|çalışıyor mu|bağlı mı|hazır mı)"),
)
# "gönderdin mi?", "sildi mi", "hazır mı": a question about what happened is not an order to do it
_ASKS_IF_RE = re.compile(r"\b\w+(?:d[ıiuü]|t[ıiuü]|m[ıiuü]ş)(?:n|m|k|niz|nız)?\s+m[ıiuü](?:y[dm]\w*|s[ıiuü]n)?\b|\bm[ıiuü]\w*\s*\?\s*$|\b(?:neden|niye)\b")
_LOOKS_ONLY = {"status", "logs", "db_status", "ci_status", "sql", "guide", "smoke", "run", "lan"}  # asking politely ("... verir misin?") is still asking for it
_NEW_RE = re.compile(r"\b(?:yeni bir|bir \w+ (?:sitesi|uygulaması|servisi))\b|\boluştur\w*|hazırla\w*", re.IGNORECASE)
_NEEDS_PROJECT = {"deploy", "ci_run", "ci_status", "ci_add", "smoke", "db_status", "sql", "create_repo", "publish", "commit", "package", "database", "command", "lan", "stop", "logs", "run", "auto_on", "auto_off"}
_TOUCHES_MACHINE = _NEEDS_PROJECT | {"open_docker", "open_ollama", "status"}


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def parse(prompt: str) -> str:
    """The action the message asks for, "" for anything else."""
    low = _low(prompt.strip())
    if not low or len(low) > _MAX or "\n" in low:
        return ""
    for action, pattern in _PATTERNS:
        if re.search(pattern, low):
            if action in ("run", "database") and _NEW_RE.search(low):  # "... sitesi oluştur, veritabanı olsun" builds something new
                return ""
            if action not in _LOOKS_ONLY and _ASKS_IF_RE.search(low):
                return ""
            return action
    return ""


_PARTS_RE = re.compile(r"\s*(?:[\n;]+|,?\s+(?:ve(?:\s+(?:sonra|ardından))?|sonra|ardından)\s+|\.\s+)\s*")


def parse_all(prompt: str) -> list[str]:
    """Every command of a message that is nothing but commands ("projeyi çalıştır ve github'a at"), else the one it matches."""
    parts = [part for part in _PARTS_RE.split(prompt.strip()) if part]
    if 2 <= len(parts) <= 5:
        found = [parse(part) for part in parts]
        if all(found) and len(set(found)) > 1:
            return found
    single = parse(prompt)
    return [single] if single else []


def _project(history: str) -> tuple[Path | None, dict[str, Any]]:
    import revise_chat
    import workspace_builder as wb

    ws_id = revise_chat.last_workspace_id(history)
    if not ws_id:
        return None, {}
    try:
        ws_dir = wb.safe_workspace_dir(ws_id)
    except ValueError:
        return None, {}
    return (ws_dir, wb.load_workspace_meta(ws_dir)) if ws_dir.is_dir() else (None, {})


def _has_server_code(ws_dir: Path) -> bool:
    import workspace_smoke

    entry = workspace_smoke._find_entry(ws_dir)
    return entry is not None and entry.suffix == ".py" and bool(re.search(r"FastAPI|Flask", entry.read_text(encoding="utf-8", errors="replace")))


_SHARED = "**Aynı ağdaki cihazlardan:** {url}\n**Erişim kodu: `{code}`** — kod olmadan sayfa açılmaz; yalnız güvendiğin kişiye ver. Bağlantı şifresizdir (HTTPS yok); Windows güvenlik duvarı sorarsa yalnız özel ağa izin ver."


def _run(ws_dir: Path, meta: dict, *, lan: bool) -> str:
    if not meta.get("service") and not meta.get("web_database") and _has_server_code(ws_dir):
        url = project_server.start(ws_dir, lan=lan)
        address = project_run.lan_address() if lan else ""
        code = project_server.code_of(ws_dir.name)
        url += f"/?kod={code}" if code else ""
        shared = _SHARED.format(url=f"http://{address}:{url.split(':')[2]}", code=code) + "\n" if address else "Yerel ağ adresi bulunamadı (ağa bağlı değilsin).\n" if lan else ""
        return f"Proje çalışıyor: {url}\n{shared}Kapatmak için: `projeyi durdur`."
    info = project_run.start(ws_dir, meta, lan=lan)
    suffix = f"/?kod={info['code']}" if info.get("code") else ""
    lines = [f"**Proje çalışıyor:** {info['url']}{suffix}"]
    if info["lan_url"]:
        lines.append(_SHARED.format(url=info["lan_url"] + suffix, code=info["code"]))
        lines.append("Kamera ve mikrofon IP adresinden açılmaz (tarayıcılar HTTPS ister); bu bilgisayardaki adresten çalışır.")
    elif lan:
        lines.append("Yerel ağ adresi bulunamadı (ağa bağlı değilsin).")
    if info["kind"] == "service":
        lines.append(f"Deneme: {info['url']}/health")
    lines.append("Kapatmak için `projeyi durdur`, kayıtlar için `logları göster` yaz.")
    return "\n\n".join(lines)


def _stop(ws_dir: Path, *_: Any) -> str:
    server = project_server.stop(ws_dir.name)
    return "Proje durduruldu; veriler duruyor." if project_run.stop(ws_dir.name) or server else "Bu projenin çalışan bir kopyası yok."


def _logs(ws_dir: Path, *_: Any) -> str:
    text = project_run.logs(ws_dir.name)
    return f"```\n{text or '(günlük boş)'}\n```" if project_run.running() else "Bu projenin çalışan bir kopyası yok. Önce `projeyi çalıştır` yaz."


def _command(ws_dir: Path, meta: dict, prompt: str) -> str:
    command = re.sub(r"^\s*(?:terminal(?:de)?\s*:|komut\s*:|\$)\s*", "", prompt, flags=re.IGNORECASE).strip().strip("`")
    return f"`{command}` yalıtılmış kapta (internetsiz, projenin kopyasında):\n```\n{project_run.run_command(ws_dir, meta, command)}\n```"


def _publish(ws_dir: Path, meta: dict, prompt: str, *, create: bool = False) -> str:
    low = _low(prompt)
    url = github_flow.repository_url(prompt)
    visibility = ("public" if "herkese açık" in low or "public" in low else "private") if create else ""
    return github_flow.publish(ws_dir, str(meta.get("name") or ws_dir.name), "Proje güncellendi", url=url, create=visibility)


def _create_repo(ws_dir: Path, meta: dict, prompt: str) -> str:
    return _publish(ws_dir, meta, prompt, create=True)


def _commit(ws_dir: Path, meta: dict, _prompt: str) -> str:
    made = github_flow.commit(ws_dir, f"{meta.get('name') or ws_dir.name}: kayıt")
    return f"Commit yapıldı: `{made}`. GitHub'a göndermek için `github'a at` yaz." if made else "Kaydedilecek yeni değişiklik yok."


def _auto(on: bool) -> Callable[..., str]:
    def apply(ws_dir: Path, meta: dict, _prompt: str) -> str:
        import workspace_builder as wb

        meta["git_auto"] = on
        wb.save_workspace_meta(ws_dir, meta)
        if not on:
            return "Otomatik gönderim kapatıldı. Değişiklikler yine commit'lenir, göndermek için `github'a at` yaz."
        if github_flow.remote(ws_dir):
            return f"Otomatik gönderim açık: sohbetten yaptığın her değişiklik commit'lenip {github_flow.remote(ws_dir)} adresine gönderilecek."
        return "Otomatik gönderim açıldı, ama proje henüz bir GitHub deposuna bağlı değil. Bir kez `github'a at` yaz."

    return apply


def _package(ws_dir: Path, _meta: dict, prompt: str) -> str:
    import workspace_requirements

    name = prompt.replace(":", " ").split()[-1].strip("`")
    return workspace_requirements.add_package(ws_dir, name)


def _database(ws_dir: Path, meta: dict, prompt: str) -> str:
    import workspace_builder as wb

    project_run_note = web_database.add(ws_dir, meta, prompt)
    wb.save_workspace_meta(ws_dir, meta)
    version = wb.create_snapshot(ws_dir, "Veritabanı eklendi")
    meta.update(versions=wb.list_snapshots(ws_dir), active_version=version["version"])
    wb.save_workspace_meta(ws_dir, meta)
    committed = github_flow.after_change(ws_dir, "Veritabanı eklendi", push=bool(meta.get("git_auto")))
    return project_run_note + (f"\n\n{committed}" if committed else "")


def _ci_add(ws_dir: Path, meta: dict, _prompt: str) -> str:
    import workspace_builder as wb

    reply = ci_flow.write(ws_dir, meta)
    version = wb.create_snapshot(ws_dir, "CI/CD eklendi")
    meta.update(versions=wb.list_snapshots(ws_dir), active_version=version["version"])
    wb.save_workspace_meta(ws_dir, meta)
    committed = github_flow.after_change(ws_dir, "CI/CD eklendi", push=bool(meta.get("git_auto")))
    return reply + (f"\n\n{committed}" if committed else "")


def _smoke(ws_dir: Path, meta: dict, _prompt: str) -> str:
    return project_check.smoke(ws_dir, meta)


_HANDLERS: dict[str, Callable[..., str]] = {
    "ci_add": _ci_add, "ci_run": lambda ws, meta, prompt: ci_flow.run(ws, meta), "ci_status": lambda ws, meta, prompt: ci_flow.status(ws),
    "deploy": deploy_flow.deploy, "smoke": _smoke, "db_status": lambda ws, meta, prompt: project_check.database_report(ws),
    "sql": lambda ws, meta, prompt: project_check.query(ws, prompt.split(":", 1)[1]),
    "run": lambda ws, meta, prompt: _run(ws, meta, lan=False), "lan": lambda ws, meta, prompt: _run(ws, meta, lan=True),
    "stop": _stop, "logs": _logs, "command": _command, "publish": _publish, "create_repo": _create_repo, "commit": _commit, "auto_on": _auto(True),
    "auto_off": _auto(False), "package": _package, "database": _database,
}


def perform(action: str, prompt: str, history: str) -> str:
    if action == "guide":
        return ("GitHub bağlı görünüyor; projeyi göndermek için `github'a at` yazman yeterli.\n\n" if github_flow.signed_in() else "") + github_flow.guide()
    if action == "status":
        return machine.status()
    if action in ("open_docker", "open_ollama"):
        return machine.open_docker() if action == "open_docker" else machine.open_ollama()
    ws_dir, meta = _project(history)
    if ws_dir is None:
        return "Bu sohbette henüz bir proje yok. Önce projeyi oluşturalım (ör. \"stok takip uygulaması istiyorum\"), sonra bunu yaparım."
    if meta.get("plan_only"):
        return "Bu henüz yalnız bir plan. Önce **onaylıyorum** yaz; proje kurulunca çalıştırıp gönderebiliriz."
    return _HANDLERS[action](ws_dir, meta, prompt)


async def _answer_all(actions: list[str], prompt: str, history: str) -> AsyncIterator[str]:
    parts = [part for part in _PARTS_RE.split(prompt.strip()) if part] if len(actions) > 1 else [prompt]
    for number, (action, part) in enumerate(zip(actions, parts, strict=True)):
        if number:
            yield f"\n\n---\n**Sıradaki:** {part}\n\n"
        async for piece in _answer(action, part, history):
            yield piece


async def _guess(prompt: str) -> AsyncIterator[str]:
    """A wish no pattern recognised: run it only when it merely looks, otherwise say how to ask for it."""
    yield "Ne istediğini anlamaya çalışıyorum...\n\n"
    try:
        action = await chat_intent.classify(prompt)
    except chat_stream.FAILURES:
        action = ""
    yield chat_intent.not_understood(action)


def _asks_what_happened(prompt: str) -> bool:
    low = _low(prompt)
    return len(low) <= 300 and bool(_ASKS_IF_RE.search(low)) and bool(re.search(r"gönder|github|commit|\bpush|dağıt|yayınla|yükle|\bsil|temizle|çalıştır|kaydet", low)) and not re.search(r"\bneden\b|\bniye\b|nasıl", low)


async def _facts(history: str) -> AsyncIterator[str]:
    ws_dir, meta = _project(history)
    yield await asyncio.to_thread(chat_report.report, ws_dir, meta)


def _guessable(prompt: str, history: str) -> bool:
    import assistant_cad_cnc as cad
    import panel_revise
    import revise_chat

    if not chat_intent.sounds_like_a_request(prompt) or cad.is_project_build_request(prompt, None) or _ASKS_IF_RE.search(_low(prompt)):
        return False
    if revise_chat.is_revision(prompt) or revise_chat._UI_RE.search(prompt) or panel_revise.new_palette(prompt, ("", "", "", "", "")):
        return False  # a change to the code or its look, handled by the revision path
    return _project(history)[0] is not None


async def _answer(action: str, prompt: str, history: str) -> AsyncIterator[str]:
    if action == "deploy" and deploy_flow.target_of(prompt)[0]:
        yield "Sunucuya bağlanılıyor; proje gönderilip orada kuruluyor (ilk seferde birkaç dakika sürebilir)...\n\n"
    if action == "ci_run":
        yield "Boru hattının adımları çalıştırılıyor...\n\n"
    if action in ("run", "lan", "smoke"):
        yield "Proje ayağa kaldırılıyor (ilk seferde derleme sürebilir)...\n\n"
    try:
        yield await asyncio.to_thread(perform, action, prompt, history)
    except (OSError, ValueError) as exc:
        yield f"Yapılamadı: {exc}"


def _plan_reply(prompt: str, history: str) -> StreamingResponse | None:
    """Plan first, then change the plan or build it once approved."""
    import assistant_cad_cnc as cad
    import assistant_stream_fastpaths as fp

    ws_dir, meta = _project(history)
    if meta.get("plan_only") and ws_dir is not None:
        if arch_plan.is_approval(prompt):
            return fp._try_project_build_fastpath(arch_plan.approved(ws_dir), None, "[]", False)
        if not cad.is_project_build_request(prompt, None) and "?" not in prompt:
            return chat_stream.reply(_events(arch_plan.stream(str(meta.get("prompt") or ""), ws_dir, prompt)), "mimari-plan", "proje")
    if arch_plan.wants_plan(prompt) and len(prompt.split()) > 3:
        return chat_stream.reply(_events(arch_plan.stream(prompt)), "mimari-plan", "proje")
    return None


async def _events(source: AsyncIterator[dict[str, Any]]) -> AsyncIterator[Any]:
    async for event in source:
        yield f"{event['message']}\n\n" if event["type"] == "status" else event["content"] if event["type"] == "token" else event


def _conversation_key(ws_dir: Path | None, history: str, prompt: str) -> str:
    """Which conversation a waiting command belongs to: its project, else its opening message."""
    if ws_dir is not None:
        return ws_dir.name
    try:
        items = json.loads(history or "[]")
        return "sohbet:" + str(items[0].get("text", ""))[:200] if items else "sohbet:" + prompt[:200]
    except (ValueError, TypeError, AttributeError, KeyError):
        return "sohbet:"


def _last_answer(history: str) -> str:
    try:
        items = json.loads(history or "[]")
        return next((str(i.get("text", "")) for i in reversed(items) if i.get("role") == "assistant"), "")
    except (ValueError, TypeError, AttributeError):
        return ""


def _terminal(prompt: str, history: str) -> StreamingResponse | None:
    ws_dir, _ = _project(history)
    key = _conversation_key(ws_dir, history, prompt)
    if not (kind := chat_shell.kind_of(prompt, key, _last_answer(history))):
        return None
    if not host_gate.OPERATOR.get():
        return chat_stream.reply(_say(_OWNER_ONLY), "terminal", "proje")
    return chat_stream.reply(chat_shell.answer(kind, prompt, key, chat_shell.folder(ws_dir)), "terminal", "proje")


def fastpath(prompt: str, history: str, has_file: bool) -> StreamingResponse | None:
    if has_file:
        return None
    if (terminal := _terminal(prompt, history)) is not None:
        return terminal
    actions = parse_all(prompt)
    if not actions and _asks_what_happened(prompt):
        return chat_stream.reply(_facts(history), "proje-komut", "proje")
    if not actions:
        if (planned := _plan_reply(prompt, history)) is not None:
            return planned
        return chat_stream.reply(_guess(prompt), "proje-komut", "proje") if _guessable(prompt, history) else None
    if any(action in _TOUCHES_MACHINE for action in actions) and not host_gate.OPERATOR.get():
        return chat_stream.reply(_say(_OWNER_ONLY), "proje-komut", "proje")
    return chat_stream.reply(_answer_all(actions, prompt, history), "proje-komut", "proje")


async def _say(text: str) -> AsyncIterator[str]:
    yield text
