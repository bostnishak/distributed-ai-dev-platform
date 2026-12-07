"""The service's code is written by the local model; the platform only builds, runs and calls it.

The black-box tests are the specification and the judge. Their report goes back to the model until they pass.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import app_craft
import build_clock
import service_kit
import service_run
from prompt_loader import load_prompt

REPAIRS = 4
REPAIR_S = 600  # a repair round plus what follows it (the pages) needs about this long
_FILE_RE = re.compile(r"^#{2,4}[ \t]*`?([\w./]+)`?[^\n]*\n+```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
_SOURCES = {
    "python": ("server.py", "handler.py"), "node": ("server.js", "handler.js"), "go": ("server.go", "handler.go", "store.go"),
    "java": ("Main.java", "Json.java", "Handler.java"), "rust": ("main.rs",), "csharp": ("Program.cs",),
    **{key: (language.source,) for key, language in service_run.LANGUAGES.items() if key not in ("python", "node", "go", "java", "rust", "csharp")},
}
CHAT_FILES = ("server.py", "static/index.html")
_BUILD_FILES = ("Cargo.toml", "app.csproj", "app.fsproj", "app.vbproj")  # which libraries the closed build environment has; configuration, not code


def files_in(answer: str, allowed: tuple[str, ...]) -> dict[str, str]:
    return {name: body for name, body in _FILE_RE.findall(answer) if name in allowed}


def _brief(ws_dir: Path, prompt: str, contract: Any, language: service_run.Language, names: tuple[str, ...]) -> str:
    given = [f"{name}:\n```\n{(ws_dir / name).read_text(encoding='utf-8')}```" for name in _BUILD_FILES if (ws_dir / name).is_file()]
    resources = (ws_dir / "resources.json").read_text(encoding="utf-8") if (ws_dir / "resources.json").is_file() else "[]"
    return "\n\n".join([
        f"İstek: {prompt}", f"Dil: {service_run.NAMES.get(language.key, language.key)}. Yazman gereken dosyalar: {', '.join(names)}. Derleme: `{language.build}` ; çalıştırma: `{language.start}`.",
        f"Bu dilde kullanılabilecekler: {notes(language.key)}",
        *given, contract.text, f"resources.json:\n```json\n{resources}\n```", f"Seni sınayacak test (test_api.py):\n```python\n{contract.test}```"])


def notes(key: str) -> str:
    """How a service is written in the language with what the closed build environment has."""
    return next((line.split(":", 1)[1].strip() for line in load_prompt("lang_notes.txt").splitlines() if line.startswith(f"{key}:")), "standart kitaplık")


def _save(ws_dir: Path, written: dict[str, str]) -> None:
    for name, body in written.items():
        (ws_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (ws_dir / name).write_text(body, encoding="utf-8", newline="\n")


def _current(ws_dir: Path, names: tuple[str, ...]) -> str:
    return "\n\n".join(f"### {name}\n```\n{(ws_dir / name).read_text(encoding='utf-8')}```" for name in names if (ws_dir / name).is_file())


def prepare(ws_dir: Path, language: str, sign_in: bool) -> None:
    for name, source in service_kit.build_files(language).items():
        (ws_dir / name).write_text(load_prompt(source), encoding="utf-8")
    if sign_in:  # tells the test to demand registration and a session
        (ws_dir / "auth.contract").write_text("auth_users: üyelik ve oturum zorunlu\n", encoding="utf-8")


_UNUSED_GO = re.compile(r'(?:\./)?([\w/]+\.go):(\d+):\d+: "([^"]+)" imported and not used')


def tidy(ws_dir: Path, report: str) -> bool:
    """Compile errors that need no thinking, fixed by a program: Go's unused imports. Whether a file changed."""
    changed = False
    for name, line, package in {m.groups() for m in _UNUSED_GO.finditer(report)}:
        source = ws_dir / name
        if not source.is_file():
            continue
        lines = source.read_text(encoding="utf-8").splitlines(keepends=True)
        number = int(line) - 1
        if 0 <= number < len(lines) and f'"{package}"' in lines[number]:
            lines[number] = ""
            source.write_text("".join(lines), encoding="utf-8", newline="\n")
            changed = True
    return changed


async def write(ws_dir: Path, prompt: str, contract: Any, language: service_run.Language, model: str) -> AsyncIterator[dict[str, Any]]:
    """Status lines, then {"type": "verdict", "result", "warnings"}; the files hold the best attempt."""
    chat = contract.kind == "chat"
    names, system = CHAT_FILES if chat else _SOURCES[language.key], load_prompt("craft_chat.txt" if chat else "craft_service.txt")
    brief = _brief(ws_dir, prompt, contract, language, names)
    if not await asyncio.to_thread(service_run.available, language):
        yield {"type": "verdict", "result": "çalıştırılamadı", "warnings": [f"Teslim durumu: denenemediği için servis yazılmadı: Docker açık değil ya da {language.image} imajı yok."]}
        return
    yield {"type": "status", "message": f"Servis kodunu yapay zeka yazıyor ({model})..."}
    _save(ws_dir, files_in(await app_craft.ask(model, system, brief), names))
    best: tuple[int, str, dict[str, str]] = (-2, "", {})
    for round_no in range(REPAIRS + 1):
        yield {"type": "status", "message": "İnternete kapalı ortamda derlenip testlerle deneniyor..."}
        passed, report = await asyncio.to_thread(service_run.verify, ws_dir, language)
        if not passed and tidy(ws_dir, report):  # a compile error a program can fix: tried again without the model
            passed, report = await asyncio.to_thread(service_run.verify, ws_dir, language)
        if service_run.score(report) >= best[0]:
            best = (service_run.score(report), report, {name: (ws_dir / name).read_text(encoding="utf-8") for name in names if (ws_dir / name).is_file()})
        if passed or round_no == REPAIRS:
            break
        if not build_clock.allows(REPAIR_S):  # the user waits for the app; the best attempt so far is delivered
            yield {"type": "status", "message": "Süre sınırı: en iyi deneme teslim ediliyor"}
            break
        yield {"type": "status", "message": "Testler geçmedi, model düzeltiyor..."}
        again = f"{brief}\n\nŞu anki dosyaların:\n{_current(ws_dir, names)}\n\nDeneme sonucu:\n{report[-3000:]}\n\nHatanın nedenini bul. Değişen her dosyayı TAM olarak aynı biçimde yeniden ver."
        _save(ws_dir, files_in(await app_craft.ask(model, system, again), names))
    _save(ws_dir, best[2])
    shown = re.search(r"SONUC (\d+)/(\d+)", best[1])
    result = f"{shown[1]}/{shown[2]}" if shown else "çalıştırılamadı"
    warnings = [f"Not: servis kodunu yapay zeka yazdı ({model}), hazır iskelet kullanılmadı. Testler güvenlik denetimi yerine geçmez; gerçek kullanıcı verisiyle kullanmadan önce kodu incele."]
    if not (shown and shown[1] == shown[2]):
        failed = [line for line in best[1].splitlines() if line.startswith("FAIL ")] or best[1].splitlines()[:3]
        warnings.insert(0, "Teslim durumu: testlerin hepsi geçmedi: " + " | ".join(failed[:5])[:500])
    yield {"type": "status", "message": f"Bitti: davranış testleri {result}."}
    yield {"type": "verdict", "result": result, "warnings": warnings}
