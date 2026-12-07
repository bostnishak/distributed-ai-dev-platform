"""Backend services in several languages, proven by calling them.

The contract comes first: fixed for payments, otherwise a list of resources and their fields. The code is the
platform's tested skeleton with a real database; the model names the resources and, when the request states rules,
writes them. A rule file is kept only if every check still passes and the rule refuses the model's own bad examples.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import app_craft
import ci_flow
import emoji_policy
import json_repair
import service_craft
import service_database
import service_kit
import service_run
import service_unique
import templates_switch
from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
_RULE_ATTEMPTS = 3
_MAX_RESOURCES = 12
_PAYMENT_RE = re.compile(r"ödeme|odeme|payment|tahsilat|checkout|sanal pos", re.IGNORECASE)
_BACKEND_RE = re.compile(r"back[\s-]?end|arka ?u[cç]\w*|\bfastapi\b|\bflask\b|\bexpress\b|spring boot|\bap[iı](?:\b|['\u2019]?(?:s[iı]|ler))|\bservis\w*|\bsunucu\w*|mikroservis|microservice|altyapı\w*|altyapi\w*|\brest\b|\bendpoint|veri ?tabanı\w*|veritabani\w*|\bdatabase\b|\bsqlite\b|\bpostgres\w*|\bmysql\b")
_WISH_RE = re.compile(r"istiyorum|isterim|lazım|gerekiyor|\byap\w*|hazırla\w*|oluştur\w*|\bkur\w*|tasarla\w*|geliştir\w*|\bkodla\w*|\byaz\w*")
_NOT_RE = re.compile(r"nedir|nasıl|açıkla|hakkında|sitesi|web ?site|arayüz|frontend|\bpanel|ekran|sayfa|pdf|word|excel|sunum|düzelt|güncelle|değiştir|servis saati|servis aracı|masaüstü|masaustu|tkinter|pygame|\.exe\b|\boyun|komut satır|\bcli\b")
_SIGN_IN_RE = re.compile(r"kullanıcı girişi|giriş yap|üyelik|üye ol|\blogin\b|\bregister\b|kimlik doğrulama|şifre|parola|\bauth|\bjwt\b|oturum", re.IGNORECASE)
_RULE_RE = re.compile(r"\w+(?:[ae]m[ae]s[ıi]n|[ae]m[ae]z)\b|verilmesin|alınmasın|eklenmesin|girilmesin|silinmesin|yapılmasın|engellensin|reddedilsin|olamaz|olmasın|düşmesin|çakış|\ben fazla|\ben az|büyük olmalı|küçük olmalı|izin verme|engelle|\bkural|negatif|benzersiz|tekrar edemez|geçemez|aşamaz|aşmasın", re.IGNORECASE)
_DIALECTS = (("postgres", r"postgres\w*|\bpsql\b"), ("mysql", r"\bmysql\b|mariadb"), ("sqlite", r"sqlite|veri ?tabanı|veritaban|database|\bsql\b"))
_STOCK_ASKED_RE = re.compile(r"sto[kğ]|envanter|adet|miktar|depo|ürün|urun|stock|inventory|quantity|product|market|mağaza", re.IGNORECASE)
_STOCK_FIELD_RE = re.compile(r"(?:stock|stok)(?:_?(?:count|quantity|level|adet|miktar[ıi]?))?", re.IGNORECASE)
_TYPES = ("string", "integer", "number", "boolean")
_STORED = {key: "SQLite (data/app.db)" for key in service_run.LANGUAGES}


@dataclass(frozen=True)
class Contract:
    title: str
    kind: str  # "payment" or "crud"
    text: str  # what the service must do
    test: str  # the black-box test's source
    resources: str = ""
    assumed: str = ""  # said to the user when the platform had to fill a gap itself


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


# "teknik servis", "okul servisi": a repair shop or a school bus, not a web service
_TRADE_SERVICE_RE = re.compile(r"(?:teknik|okul|yemek|askeri|personel|oto|araç|arac|müşteri|musteri|yetkili|kurye|garson)\s+servis\w*|servis\s+(?:takip|arıza|ariza|çanta|canta|elemanı|ücreti|ucreti|süresi|suresi)")
_NAMES_API_RE = re.compile(r"(?:\bapi['\u2019]?s[iı]|back[\s-]?end['\u2019]?[iı]|arka ?ucu)\s*[.!]?$")  # "fastapi ile blog api'si": the product named is the wish


def wants_service(prompt: str) -> bool:
    """A request for a backend: a service, an API, a database or an infrastructure, not a page to look at."""
    low = _low(prompt.strip())
    if not low or len(low.split()) > 120 or _NOT_RE.search(low):
        return False
    hits = [m[0] for m in _BACKEND_RE.finditer(low)]
    if hits and all(hit.startswith("servis") for hit in hits) and (_TRADE_SERVICE_RE.search(low) or re.search(r"uygulama\w*|program\w*|\bapp\b", low)):
        return False
    return bool(hits and (_WISH_RE.search(low) or _NAMES_API_RE.search(low)))


def dialects_of(prompt: str) -> list[str]:
    """The databases the request names; a plain "veritabanı" means SQLite."""
    low = _low(prompt)
    return [name for name, pattern in _DIALECTS if re.search(pattern, low)]


def payment_contract() -> Contract:
    return Contract("Ödeme Servisi", "payment", load_prompt("service_payment_spec.txt"), load_prompt("service_payment_test.py.txt"))


def _resources(data: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for item in data.get("resources") or []:
        if not isinstance(item, dict):
            continue
        name = re.sub(r"[^a-z0-9_]", "", str(item.get("name") or "").lower())
        fields = {re.sub(r"[^A-Za-z0-9_]", "", str(k)): v for k, v in (item.get("fields") or {}).items() if v in _TYPES}
        fields = {k: v for k, v in fields.items() if k and k.lower() != "id"}
        if name and fields and name not in ("health", "auth", *(r["name"] for r in found)) and not name.startswith("auth_"):
            found.append({"name": name, "fields": fields})
    return found


def crud_contract(title: str, resources: list[dict[str, Any]], assumed: str = "") -> Contract:
    lines = ["REST SERVİSİ SÖZLEŞMESİ (testler birebir dener). Veri veritabanında saklanır.", '- GET /health -> 200 {"status":"ok"}']
    for resource in resources:
        base, fields = f"/{resource['name']}", ", ".join(f"{k}: {v}" for k, v in resource["fields"].items())
        lines += [f"Kaynak {base} alanları (hepsi zorunlu): {fields}. Adı tarih olan alan YYYY-AA-GG, saat olan SS:DD biçimindedir; metin boş olamaz, stok/fiyat/adet negatif olamaz",
                  f"- POST {base} -> 201 kayıt (alanlar + sunucunun verdiği id). Eksik alan, yanlış tür ya da bozuk JSON -> 400",
                  f'- GET {base} -> 200 {{"items":[...]}}', f"- GET {base}/{{id}} -> 200 kayıt; yoksa 404",
                  f"- PUT {base}/{{id}} -> 200 güncel kayıt (aynı doğrulama); yoksa 404", f"- DELETE {base}/{{id}} -> 200; yoksa 404"]
    return Contract(title, "crud", "\n".join(lines), load_prompt("service_crud_test.py.txt"), json.dumps(resources, ensure_ascii=False, indent=1), assumed)


async def plan_contract(prompt: str, ask_model: Any) -> Contract:
    if _PAYMENT_RE.search(prompt):
        return payment_contract()
    data = json_repair.loads_top(await ask_model(load_prompt("service_resources.txt"), prompt)) or {}
    named = _resources(data)
    if not _STOCK_ASKED_RE.search(prompt):  # a field nobody asked for ("stock" on a patient) is dropped
        for resource in named:
            resource["fields"] = {k: v for k, v in resource["fields"].items() if not _STOCK_FIELD_RE.fullmatch(k)} or resource["fields"]
    resources, left = named[:_MAX_RESOURCES], [r["name"] for r in named[_MAX_RESOURCES:]]
    assumed = f"Eksik: en fazla {_MAX_RESOURCES} veri türü kuruyorum; şunlar kurulmadı: {', '.join(left)}." if left else "" if resources else "Varsayım: istekten kaynak ve alanlar çıkarılamadı; genel bir `records` tablosu (name, amount, active) koydum. Hangi bilgileri tutacağını yazıp yeniden iste."
    resources = resources or [{"name": "records", "fields": {"name": "string", "amount": "integer", "active": "boolean"}}]
    return crud_contract(" ".join(str(data.get("title") or "REST Servisi").split())[:50], resources, assumed)


def _code(raw: str) -> str:
    blocks = re.findall(r"```[a-zA-Z#+]*\s*\n(.*?)```", raw, re.DOTALL)
    return (max(blocks, key=len) if blocks else raw.strip().strip("`")).strip() + "\n"


def _examples(raw: str, resources: str) -> list[dict[str, Any]]:
    """The {"resource","record"} examples the rules must refuse, from the JSON block of the answer."""
    known = {r["name"]: r["fields"] for r in json.loads(resources or "[]")}
    block = re.search(r"```json\s*\n(.*?)```", raw, re.DOTALL)
    data = json_repair.loads_top(block.group(1)) if block else None
    refused = (data or {}).get("refused") or []
    return [e for e in refused if isinstance(e, dict) and e.get("resource") in known and isinstance(e.get("record"), dict) and set(e["record"]) == set(known[e["resource"]])][:4]


def _rule_code(raw: str, language: str) -> str:
    fence = "python|py" if language == "python" else "javascript|js"
    blocks = re.findall(rf"```(?:{fence})\s*\n(.*?)```", raw, re.DOTALL)
    return max(blocks, key=len).strip() + "\n" if blocks else ""


async def write_rules(ws_dir: Path, prompt: str, contract: Contract, language: service_run.Language, generate: Any) -> AsyncIterator[dict[str, Any]]:
    """Ask for the business rules; keep them only when proven. The last event is {"type": "rules", "kept": bool, "report": str}."""
    name = "rules.py" if language.key == "python" else "rules.js"
    plain = (ws_dir / name).read_text(encoding="utf-8")
    report = ""
    for attempt in range(1, _RULE_ATTEMPTS + 1):
        yield {"type": "status", "message": f"İstekteki iş kuralları yazılıyor, deneme {attempt}..."}
        ask = f"İstek: {prompt}\n\nDil: {language.key}\nKaynaklar: {contract.resources}\n\nŞu dosyayı doldur ({name}):\n```\n{plain}```\n"
        if report:
            ask += f"\nÖnceki deneme geçmedi:\n{report[-1200:]}\nDüzelt."
        raw = await generate(ask)
        code, examples = _rule_code(raw, language.key), _examples(raw, contract.resources)
        if not code or not examples:
            report = "Kod bloğu ya da reddedilecek örnek kayıtlar (json bloğu) eksik."
            continue
        (ws_dir / name).write_text(code if emoji_policy.wanted(prompt) else emoji_policy.clean(code), encoding="utf-8")
        (ws_dir / "refused.json").write_text(json.dumps(examples, ensure_ascii=False, indent=1), encoding="utf-8")
        passed, report = await asyncio.to_thread(service_run.verify, ws_dir, language)
        if passed:
            yield {"type": "rules", "kept": True, "report": report}
            return
    (ws_dir / name).write_text(plain, encoding="utf-8")
    (ws_dir / "refused.json").unlink(missing_ok=True)
    yield {"type": "rules", "kept": False, "report": report}


_PAYMENT_KEYS = ("\n## Anahtarlar\nServisin varsayılan anahtarı yoktur: `PAYMENT_API_KEY` (ödeme çağrılarında `Authorization: Bearer ...`) ve `WEBHOOK_SECRET` ortam değişkeni olarak verilir. "
                 "`projeyi çalıştır` bunları kendisi üretip gösterir.\n")


def _readme(contract: Contract, language: service_run.Language, result: str) -> str:
    run = (f'docker run --rm -p 127.0.0.1:8080:8080 -v "${{PWD}}:/app" -w /app {language.image} sh -c "{language.build} && {language.start}"'
           if language.key not in service_run.TOOLCHAINS else "docker build -t app . && docker run --rm -p 127.0.0.1:8080:8080 app")
    note = "\n**Test modu:** gerçek bankaya bağlanmaz, kart numarası kabul etmez ve saklamaz. Gerçek sağlayıcıyı bağlamadan canlıda kullanma.\n" if contract.kind == "payment" else ""
    stored = _STORED.get(language.key, "data/db.json dosyası")
    return (f"# {contract.title}\n{note}{_PAYMENT_KEYS if contract.kind == 'payment' else ''}\n## Çalıştırma\nSohbete `projeyi çalıştır` yazabilir ya da kendin çalıştırabilirsin:\n```\n{run}\n```\n\n"
            f"## Test\n```\npython test_api.py http://localhost:8080\n```\nSon sonuç: {result}.\n\n"
            f"## Veriler\n{stored} içinde saklanır; yeniden başlatınca kaybolmaz.\n\n## Sözleşme\n```\n{contract.text}\n```\n")


def _notes(prompt: str, contract: Contract, language: service_run.Language) -> list[str]:
    """What the request asked for that this service does not give, said plainly."""
    notes = []
    if contract.kind == "payment":
        notes.append("Varsayım: test modu ödeme servisi yazıldı; gerçek sağlayıcı anahtarı olmadan para çekmez.")
        return notes
    if _SIGN_IN_RE.search(prompt) and not service_kit.supports_auth(language.key):
        notes.append(f"Eksik: kullanıcı girişi bu dilde ({language.key}) hazır değil; Python ya da Node.js iste.")
    if _RULE_RE.search(service_unique.rest(prompt)) and language.key not in service_kit.RULE_LANGUAGES:
        notes.append(f"Eksik: özel iş kuralları bu dilde ({language.key}) eklenemiyor; Python ya da Node.js iste.")
    return notes


def _database_note(dialects: list[str], language: str) -> str:
    server = [d for d in dialects if d != "sqlite"]
    if not server or (len(server) == 1 and language == "python"):
        return ""
    return f"Not: {', '.join(server)} için şema ve docker-compose.yml yazıldı; servisin kendisi {_STORED.get(language, 'dosya deposu')} kullanıyor."


def _write_resources(ws_dir: Path, prompt: str, contract: Contract) -> None:
    if not contract.resources:
        return
    (ws_dir / "resources.json").write_text(contract.resources, encoding="utf-8")
    if unique := service_unique.detect(prompt, json.loads(contract.resources)):
        (ws_dir / "unique.json").write_text(json.dumps(unique, ensure_ascii=False), encoding="utf-8")


async def stream_generate(prompt: str, model: str) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    language = service_run.LANGUAGES[service_run.language_of(prompt)]

    async def plan(instruction: str, ask: str) -> str:
        return await wb._ollama_generate(model, instruction, ask, num_predict=700, temperature=0.0)

    async def generate(ask: str) -> str:
        return await wb._ollama_generate(model, load_prompt("service_rules.txt"), ask, num_predict=2500, temperature=0.2)

    yield {"type": "status", "message": "Servisin sözleşmesi ve testleri hazırlanıyor..."}
    contract = await plan_contract(prompt, plan)
    ws_id = wb.make_workspace_id(contract.title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    dialects = dialects_of(prompt)
    database = next((d for d in dialects if d in service_database.SERVERS), "") if language.key == "python" else ""
    meta = {"id": ws_id, "name": contract.title, "project_type": "fullstack", "description": prompt[:180], "entry_point": language.source,
            "requested_dirs": [], "model": model, "prompt": prompt, "created_at": now, "updated_at": now,
            "service": {"language": language.key, "kind": contract.kind, "database": database}}
    wb.save_workspace_meta(ws_dir, meta)
    files = [{"path": language.source, "purpose": "servis"}, {"path": "test_api.py", "purpose": "davranış testleri"}, {"path": "README.md", "purpose": "kullanım"}]
    yield {"type": "plan", "workspace": meta, "files": files}
    sign_in = bool(_SIGN_IN_RE.search(prompt)) and contract.kind == "crud"
    by_model = contract.kind == "crud" and (not templates_switch.enabled() or not service_kit.has_skeleton(language.key))  # payments stay on the tested skeleton: the user kept them out
    if by_model:
        service_craft.prepare(ws_dir, language.key, sign_in)
    else:
        service_kit.install(ws_dir, language.key, contract.kind, sign_in=sign_in)
    (ws_dir / "test_api.py").write_text(contract.test, encoding="utf-8")
    _write_resources(ws_dir, prompt, contract)
    if dialects:
        service_kit.write_database_files(ws_dir, service_kit.tables_of(contract.kind, contract.resources), dialects, language.key)
    (ws_dir / ".gitignore").write_text("data/\n.env\n__pycache__/\nnode_modules/\nbin/\nobj/\n", encoding="utf-8")
    if language.key in service_run.TOOLCHAINS:
        ci_flow.write_dockerfile(ws_dir, meta)
    warnings = [*_notes(prompt, contract, language), *([contract.assumed] if contract.assumed else [])]
    if missing := service_run.unsupported_databases(prompt):
        warnings.insert(0, f"Eksik: {', '.join(missing)} desteklemiyorum; istediğin veritabanı KULLANILMADI, servis {_STORED.get(language.key, 'dosya deposu')} ile çalışıyor. Desteklenenler: SQLite, PostgreSQL, MySQL.")
    if note := _database_note(dialects, language.key):
        warnings.append(note)
    proof = service_craft.write(ws_dir, prompt, contract, language, await app_craft.model_for(None)) if by_model else _prove(ws_dir, prompt, contract, language, generate)
    async for event in proof:
        if event["type"] == "verdict":
            result, extra = event["result"], event["warnings"]
        else:
            yield event
    warnings += extra
    (ws_dir / "README.md").write_text(_readme(contract, language, result), encoding="utf-8")
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}


async def _prove(ws_dir: Path, prompt: str, contract: Contract, language: service_run.Language, generate: Any) -> AsyncIterator[dict[str, Any]]:
    """Build, run and test; add the rules if asked. The last event is {"type": "verdict", "result", "warnings"}."""
    if not await asyncio.to_thread(service_run.available, language):
        warning = f"Teslim durumu: kod yazıldı ama ÇALIŞTIRILAMADI: Docker açık değil ya da {language.image} imajı yok. Sohbete `docker durumu` yaz."
        yield {"type": "verdict", "result": "çalıştırılamadı", "warnings": [warning]}
        return
    yield {"type": "status", "message": "Derlenip internete kapalı ortamda çalıştırılıyor ve test ediliyor..."}
    passed, report = await asyncio.to_thread(service_run.verify, ws_dir, language)
    warnings: list[str] = []
    unique = (ws_dir / "unique.json").is_file()
    if passed and unique:
        warnings.append(service_unique.told(json.loads((ws_dir / "unique.json").read_text(encoding="utf-8"))))
    if passed and contract.kind == "crud" and language.key in service_kit.RULE_LANGUAGES and _RULE_RE.search(service_unique.rest(prompt) if unique else prompt):
        async for event in write_rules(ws_dir, prompt, contract, language, generate):
            if event["type"] != "rules":
                yield event
            elif event["kept"]:
                report = event["report"]
                warnings.append("İş kuralları eklendi (rules dosyası); örnek ihlaller reddediliyor. Kendi örneklerinle de dene.")
            else:
                warnings.append("Eksik: istekteki özel iş kuralı güvenilir biçimde yazılamadı; kurallar eklenmedi. Kuralı daha açık yazıp tekrar iste.")
    shown = re.search(r"SONUC (\d+/\d+)", report)
    result = shown.group(1) if shown else "çalıştırılamadı"
    if not passed:
        failed = [line for line in report.splitlines() if line.startswith("FAIL ")] or report.splitlines()[:3]
        warnings.append("Teslim durumu: testlerin hepsi geçmedi: " + " | ".join(failed[:5])[:500])
        _log.warning("servis testi geçmedi: %s", report[-800:])
    yield {"type": "status", "message": f"Bitti: davranış testleri {result}" + (" (hepsi geçti)." if passed else ".")}
    yield {"type": "verdict", "result": result, "warnings": warnings}
