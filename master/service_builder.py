"""Backend services in several languages, proven by calling them.

The contract comes first: fixed for payments, otherwise a list of resources and their fields. The black-box test is the
platform's own, so the model cannot grade itself. The model writes one source file; it is built and run offline in
Docker, and compile errors and failed checks go back to it until they pass or the attempts run out.
"""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import emoji_policy
import json_repair
import panel_plan
import service_run
from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
_ATTEMPTS = 5
_MAX_ATTEMPTS = 9  # while the score keeps rising there is reason to go on
_ATTEMPT_S = 100
_PAYMENT_RE = re.compile(r"ödeme|odeme|payment|tahsilat|checkout|sanal pos", re.IGNORECASE)
_BACKEND_RE = re.compile(r"back[\s-]?end|\bap[iı](?:\b|['\u2019]?(?:s[iı]|ler))|\bservis\w*|\bsunucu\w*|mikroservis|microservice|altyapı\w*|altyapi\w*|\brest\b|\bendpoint")
_WISH_RE = re.compile(r"istiyorum|isterim|lazım|gerekiyor|\byap\w*|hazırla\w*|oluştur\w*|\bkur\w*|tasarla\w*|geliştir\w*|\bkodla\w*|\byaz\w*")
_NOT_RE = re.compile(r"nedir|nasıl|açıkla|hakkında|sitesi|web ?site|arayüz|frontend|\bpanel|ekran|sayfa|pdf|word|excel|sunum|düzelt|güncelle|değiştir|servis saati|servis aracı")
_TYPES = ("string", "integer", "number", "boolean")


@dataclass(frozen=True)
class Contract:
    title: str
    kind: str  # "payment" or "crud"
    text: str  # what the model is told
    test: str  # the black-box test's source
    resources: str = ""


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def wants_service(prompt: str) -> bool:
    """A request for a backend: a service, an API or an infrastructure, not a page to look at."""
    low = _low(prompt.strip())
    if not low or len(low.split()) > 120 or _NOT_RE.search(low):
        return False
    return bool(_BACKEND_RE.search(low) and _WISH_RE.search(low))


def payment_contract() -> Contract:
    return Contract("Ödeme Servisi", "payment", load_prompt("service_payment_spec.txt"), load_prompt("service_payment_test.py.txt"))


def _resources(data: dict[str, Any]) -> list[dict[str, Any]]:
    found = []
    for item in data.get("resources") or []:
        if not isinstance(item, dict):
            continue
        name = re.sub(r"[^a-z0-9_]", "", str(item.get("name") or "").lower())
        fields = {re.sub(r"\W", "", str(k)): v for k, v in (item.get("fields") or {}).items() if v in _TYPES and re.sub(r"\W", "", str(k)) not in ("", "id")}
        if name and fields and name not in ("health", *(r["name"] for r in found)):
            found.append({"name": name, "fields": fields})
    return found[:3]


def crud_contract(title: str, resources: list[dict[str, Any]]) -> Contract:
    lines = ["REST SERVİSİ SÖZLEŞMESİ (testler birebir dener). Sunucu 0.0.0.0 adresinde PORT ortam değişkenindeki portta (yoksa 8080) dinler. Veri bellekte; kilit kullan.",
             '- GET /health -> 200 {"status":"ok"}']
    for resource in resources:
        base, fields = f"/{resource['name']}", ", ".join(f"{k}: {v}" for k, v in resource["fields"].items())
        lines += [f"Kaynak {base} alanları (hepsi zorunlu): {fields}",
                  f"- POST {base} -> 201 kayıt (alanlar + sunucunun verdiği id). Eksik alan, yanlış tür ya da bozuk JSON -> 400",
                  f'- GET {base} -> 200 {{"items":[...]}}', f"- GET {base}/{{id}} -> 200 kayıt; yoksa 404",
                  f"- PUT {base}/{{id}} -> 200 güncel kayıt (aynı doğrulama); yoksa 404", f"- DELETE {base}/{{id}} -> 200; yoksa 404"]
    return Contract(title, "crud", "\n".join(lines), load_prompt("service_crud_test.py.txt"), json.dumps(resources, ensure_ascii=False, indent=1))


async def plan_contract(prompt: str, ask_model: Any) -> Contract:
    if _PAYMENT_RE.search(prompt):
        return payment_contract()
    instruction = ('Yalnız JSON döndür: {"title": "servis adı", "resources": [{"name": "kucuk_harf_cogul_ingilizce", "fields": {"alan_adi": "string|integer|number|boolean"}}]}. '
                   "İstekteki konunun gerçek bir serviste tutacağı 1-3 kaynağı ve her biri için 3-5 alanı yaz. Alan adlarında Türkçe harf kullanma. id yazma.")
    data = json_repair.loads_top(await ask_model(instruction, prompt)) or {}
    resources = _resources(data) or [{"name": "records", "fields": {"name": "string", "amount": "integer", "active": "boolean"}}]
    return crud_contract(" ".join(str(data.get("title") or "REST Servisi").split())[:50], resources)


def _code(raw: str) -> str:
    blocks = re.findall(r"```[a-zA-Z#+]*\s*\n(.*?)```", raw, re.DOTALL)
    return (max(blocks, key=len) if blocks else raw.strip().strip("`")).strip() + "\n"


def _redefined(code: str) -> str:
    """Python silently keeps only the last of two methods or functions with one name: say so."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return ""
    for node in ast.walk(tree):
        names = [child.name for child in getattr(node, "body", []) or [] if isinstance(child, (ast.FunctionDef, ast.ClassDef))] if isinstance(node, (ast.Module, ast.ClassDef)) else []
        if twice := sorted({n for n in names if names.count(n) > 1}):
            return f"\nUYARI: {', '.join(twice)} birden çok kez tanımlanmış; yalnız sonuncusu geçerli oluyor. Tek tanımda birleştir."
    return ""


_OWN_SERVER_RE = re.compile(r"BaseHTTPRequestHandler|HTTPServer|serve_forever|createServer|ListenAndServe|http" + chr(92) + r".HandleFunc|HttpServer|func main" + chr(92) + r"(|static void main")


def _own_server(code: str, language: service_run.Language) -> bool:
    return bool(language.plumbing and language.key != "csharp" and _OWN_SERVER_RE.search(code))


def _ask(prompt: str, contract: Contract, language: service_run.Language, previous: str, report: str) -> str:
    route = f"\n{load_prompt(f'service_route_{language.key}.txt')}" if language.key in ("python", "node", "go", "java") else ""
    base = f"İstek: {prompt}\n\nDil: {language.key}. Dosya adı: {language.source}. Dil notları: {language.notes}\n{route}\n{contract.text}\n"
    if not report:
        return base
    if not previous:  # stuck on the same result: a fresh start beats patching the same code again
        failed = "\n".join(line for line in report.split("\n") if line.startswith(("FAIL", "DERLEME", "BAŞLATMA")))[:1500]
        return f"{base}\nÖnceki denemeler şu kontrollerde kaldı:\n{failed}\nBu kez baştan, sade ve dikkatli yaz."
    return f"{base}\nÖnceki kod:\n```\n{previous[:9000]}\n```\nÇalıştırınca çıkan sonuç:\n{report[-2500:]}\n\nHataları gider; geçen davranışları bozma. Dosyanın tamamını yeniden yaz."


def _write_test(ws_dir: Path, contract: Contract, language: service_run.Language) -> None:
    (ws_dir / "test_api.py").write_text(contract.test, encoding="utf-8")
    for name, template in language.plumbing:
        (ws_dir / name).write_text(load_prompt(template), encoding="utf-8")
    if contract.resources:
        (ws_dir / "resources.json").write_text(contract.resources, encoding="utf-8")


async def write_service(ws_dir: Path, prompt: str, contract: Contract, language: service_run.Language, generate: Any) -> AsyncIterator[dict[str, Any]]:
    """Attempts until every check passes; the best attempt stays. The last event is {"type": "result", ...}."""
    _write_test(ws_dir, contract, language)
    seconds = panel_plan.budget_seconds(prompt)
    deadline = time.monotonic() + seconds * 0.85 if seconds else 0.0
    source = ws_dir / language.source
    best_code, best_report, best_score = "", "yazılamadı", -2
    code, report = "", ""
    scores: list[int] = []
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        if attempt > _ATTEMPTS and not (len(scores) > 2 and max(scores[-2:]) > max(scores[:-2])):
            break
        if attempt > 1 and deadline and time.monotonic() + _ATTEMPT_S > deadline:
            break
        yield {"type": "status", "message": f"Servis yazılıyor, deneme {attempt} ({language.key})..."}
        stuck = len(scores) > 1 and scores[-1] == scores[-2]
        previous = "" if stuck else best_code or code
        code = _code(await generate(_ask(prompt, contract, language, previous, best_report + _redefined(previous) if attempt > 1 else "")))
        if not emoji_policy.wanted(prompt):
            code = emoji_policy.clean(code)
        source.write_text(code, encoding="utf-8")
        yield {"type": "status", "message": "Derlenip internete kapalı ortamda çalıştırılıyor ve test ediliyor..."}
        refused = _own_server(code, language)
        passed, report = (False, "BAŞLATMA HATASI: kendi sunucunu/main işlevini yazmışsın. Sunucu HAZIR; yalnız handle işlevini ve yardımcılarını yaz.") if refused else await asyncio.to_thread(service_run.verify, ws_dir, language)
        score = service_run.score(report)
        scores.append(score)
        shown = re.search(r"SONUC (\d+/\d+)", report)
        yield {"type": "status", "message": f"Test sonucu: {shown.group(1) if shown else report.splitlines()[0]}"}
        _log.warning("servis denemesi %s: %s", attempt, shown.group(1) if shown else report[:300])
        if score > best_score:
            best_code, best_report, best_score = code, report, score
        if passed:
            break
    source.write_text(best_code, encoding="utf-8")
    yield {"type": "result", "report": best_report, "passed": best_score >= 0 and "FAIL " not in best_report}


def _readme(contract: Contract, language: service_run.Language, report: str, passed: bool) -> str:
    result = re.search(r"SONUC (\d+/\d+)", report)
    run = f'docker run --rm -p 8080:8080 -v "${{PWD}}:/app" -w /app {language.image} sh -c "{language.build} && {language.start}"'
    note = "\n**Test modu:** gerçek bankaya bağlanmaz, kart numarası kabul etmez ve saklamaz. Gerçek sağlayıcıyı bağlamadan canlıda kullanma.\n" if contract.kind == "payment" else ""
    return (f"# {contract.title}\n{note}\n## Çalıştırma\n```\n{run}\n```\n\n## Test\n```\npython test_api.py http://localhost:8080\n```\n"
            f"Son sonuç: {result.group(1) if result else 'çalıştırılamadı'} ({'hepsi geçti' if passed else 'eksik var'}). Veriler bellekte tutulur; kalıcı veritabanı yok.\n\n"
            f"## Sözleşme\n```\n{contract.text}\n```\n")


async def stream_generate(prompt: str, model: str) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    language = service_run.LANGUAGES[service_run.language_of(prompt)]

    async def generate(ask: str) -> str:
        return await wb._ollama_generate(model, load_prompt("service_system.txt"), ask, num_predict=6000, temperature=0.2)

    async def plan(instruction: str, ask: str) -> str:
        return await wb._ollama_generate(model, instruction, ask, num_predict=600, temperature=0.0)

    yield {"type": "status", "message": "Servisin sözleşmesi ve testleri hazırlanıyor..."}
    contract = await plan_contract(prompt, plan)
    ws_id = wb.make_workspace_id(contract.title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": contract.title, "project_type": "fullstack", "description": prompt[:180], "entry_point": language.source,
            "requested_dirs": [], "model": model, "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    files = [{"path": language.source, "purpose": "servis"}, {"path": "test_api.py", "purpose": "davranış testleri"}, {"path": "README.md", "purpose": "kullanım"}]
    yield {"type": "plan", "workspace": meta, "files": files}
    warnings: list[str] = []
    report, passed = "", False
    if not await asyncio.to_thread(service_run.available, language):
        source = _code(await generate(_ask(prompt, contract, language, "", "")))
        (ws_dir / language.source).write_text(source, encoding="utf-8")
        _write_test(ws_dir, contract, language)
        warnings.append(f"Teslim durumu: kod yazıldı ama ÇALIŞTIRILAMADI: Docker ya da {language.image} imajı yok. İmajı indirip test_api.py ile dene.")
    else:
        async for event in write_service(ws_dir, prompt, contract, language, generate):
            if event["type"] == "result":
                report, passed = event["report"], event["passed"]
            else:
                yield event
        if not passed:
            failed = [line for line in report.splitlines() if line.startswith("FAIL ")] or report.splitlines()[:3]
            warnings.append("Teslim durumu: testlerin hepsi geçmedi: " + " | ".join(failed[:5])[:500])
    (ws_dir / "README.md").write_text(_readme(contract, language, report, passed), encoding="utf-8")
    result = re.search(r"SONUC (\d+/\d+)", report)
    if result:
        yield {"type": "status", "message": f"Bitti: davranış testleri {result.group(1)}" + (" (hepsi geçti)." if passed else ".")}
    if contract.kind == "payment":
        warnings.append("Varsayım: test modu ödeme servisi yazıldı; gerçek sağlayıcı anahtarı olmadan para çekmez.")
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}
