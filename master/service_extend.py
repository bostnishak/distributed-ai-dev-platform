"""A new function of a service ("add a report that ...", "sort them with ..."): written by the model, kept only when the
service's own tests still pass and the example the model worked out by hand gives that answer.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import emoji_policy
import json_repair
import service_run
from prompt_loader import load_prompt

_ATTEMPTS = 4
_FILES = {"python": "extra.py", "node": "extra.js"}


def parse(raw: str, language: str, resources: list[dict[str, Any]], *, optional: tuple[str, ...] = ()) -> tuple[str, dict[str, Any]] | None:
    """(code, {"actions", "check"}) when the answer is complete and uses only known resources."""
    fence = "python|py" if language == "python" else "javascript|js"
    code = re.findall(rf"```(?:{fence})\s*\n(.*?)```", raw, re.DOTALL)
    block = re.search(r"```json\s*\n(.*?)```", raw, re.DOTALL)
    data = (json_repair.loads_top(block.group(1)) if block else None) or {}
    added = [f for f in data.get("new_fields") or [] if isinstance(f, dict) and f.get("type") in ("string", "integer", "number", "boolean")
             and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,30}", str(f.get("name") or "")) and str(f.get("name")).lower() != "id"]
    known = {r["name"]: {*r["fields"], *(str(f["name"]) for f in added if f.get("resource") == r["name"])} for r in resources}
    added = [f for f in added if f.get("resource") in known]
    check = data.get("check") if isinstance(data.get("check"), dict) else {}
    actions = [a for a in data.get("actions") or [] if isinstance(a, dict) and a.get("label") and str(a.get("path", "")).startswith("/")]
    setup = [s for s in check.get("setup") or [] if isinstance(s, dict) and s.get("resource") in known and isinstance(s.get("record"), dict) and set(s["record"]) - set(optional) == known[s["resource"]]][:12]
    path = str(check.get("path") or "")
    if not code or not actions or not path.startswith("/") or path.split("/")[1] in known or not setup or not isinstance(check.get("expect"), dict) or not check["expect"]:
        return None
    return max(code, key=len).strip() + "\n", {"new_fields": added, "actions": actions, "check": {"setup": setup, "method": str(check.get("method") or "GET"), "path": path, "status": int(check.get("status") or 200), "expect": check["expect"]}}


async def add(ws_dir: Path, language: service_run.Language, prompt: str, generate: Any) -> AsyncIterator[dict[str, Any]]:
    """Status events, then {"type": "result", "kept", "actions", "report"}."""
    name = _FILES[language.key]
    resources_file = ws_dir / "resources.json"
    payment = not resources_file.is_file()
    original = "" if payment else resources_file.read_text(encoding="utf-8")
    resources = [{"name": "payments", "fields": {"amount": "integer", "currency": "string", "card_token": "string"}}] if payment else json.loads(original)
    instruction = load_prompt("svc_extend.txt") + (load_prompt("svc_extend_pay.txt") if payment else "")
    target, checks_file = ws_dir / name, ws_dir / "extra_checks.json"
    before = target.read_text(encoding="utf-8")
    old_checks = json.loads(checks_file.read_text(encoding="utf-8")) if checks_file.is_file() else []
    report = ""
    for attempt in range(1, _ATTEMPTS + 1):
        yield {"type": "status", "message": f"İşlev yazılıyor, deneme {attempt}..."}
        ask = f"İstek: {prompt}\n\nDil: {language.key}\nKaynaklar: {json.dumps(resources, ensure_ascii=False)}\n"
        if old_checks:
            ask += f"\nMevcut {name} (içindeki işlevleri KORU, yenisini ekle):\n```\n{before[:5000]}\n```\n"
        if report:
            ask += f"\nÖnceki deneme geçmedi:\n{report[-1400:]}\nKodu ya da yanlış hesapladığın beklenen değeri düzelt.\n"
        raw = await generate(instruction, ask)
        answer = parse(raw, language.key, resources, optional=("capture",) if payment else ())
        if answer is None:
            report = "İki blok eksik ya da geçersiz: kod, actions ve (tüm alanlı setup + expect içeren) check gerekli."
            continue
        code, described = answer
        if payment:
            described["new_fields"] = []  # a payment's record is fixed
        else:
            resources_file.write_text(json.dumps(with_fields(resources, described["new_fields"]), ensure_ascii=False, indent=1), encoding="utf-8")
        target.write_text(code if emoji_policy.wanted(prompt) else emoji_policy.clean(code), encoding="utf-8")
        checks_file.write_text(json.dumps([*old_checks, described["check"]], ensure_ascii=False, indent=1), encoding="utf-8")
        yield {"type": "status", "message": "Servis yeniden test ediliyor (eski testler + yeni işlevin örneği)..."}
        passed, report = await asyncio.to_thread(service_run.verify, ws_dir, language)
        if passed:
            yield {"type": "result", "kept": True, "actions": described["actions"], "check": described["check"], "report": report, "new_fields": described["new_fields"]}
            return
        report = "\n".join(line for line in report.splitlines() if line.startswith(("FAIL", "DERLEME", "BAŞLATMA")) or "Error" in line) or report
    target.write_text(before, encoding="utf-8")
    if not payment:
        resources_file.write_text(original, encoding="utf-8")
    checks_file.write_text(json.dumps(old_checks, ensure_ascii=False, indent=1), encoding="utf-8")
    yield {"type": "result", "kept": False, "actions": [], "check": {}, "report": report}


def with_fields(resources: list[dict[str, Any]], added: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The resources with the new fields."""
    return [{"name": r["name"], "fields": {**r["fields"], **{f["name"]: f["type"] for f in added if f["resource"] == r["name"]}}} for r in resources]


def remember_actions(ws_dir: Path, actions: list[dict[str, Any]]) -> None:
    """Buttons for the new function in the management screen (kept even when the screen is added later)."""
    folder = ws_dir / "ui"
    folder.mkdir(exist_ok=True)
    stored = folder / "actions.json"
    known = json.loads(stored.read_text(encoding="utf-8")) if stored.is_file() else []
    paths = {a["path"] for a in actions}
    stored.write_text(json.dumps([*(a for a in known if a["path"] not in paths), *actions], ensure_ascii=False, indent=1), encoding="utf-8")
