"""The integration agent: the running app is checked against the specification and what is missing is written.

Every endpoint the specification lists is looked for in the running backend's own route list; missing ones are written by
the coder model into backend/main.py. Every page the specification lists is written by the model as a page that calls
those endpoints, with the agents' draft as its starting point. At the end each endpoint is called and each page is
opened in a real browser; what still fails is said, not hidden.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from prompt_loader import load_prompt

_CODE_RE = re.compile(r"```(?:python|py|html)?\s*\n(.*?)```", re.DOTALL)
_SAMPLES = {"string": "deneme", "integer": 1, "number": 1.5, "boolean": True, "date": "2026-12-01", "datetime": "2026-12-01T10:00:00"}
REPAIRS = 3
# what a page is for, read from its name and description, and what that page must then contain
_PURPOSES = (
    (re.compile(r"ekle|ekleme|oluştur|olustur|yeni|kayıt ol|kayit|form|başvuru|rezervasyon", re.IGNORECASE), "POST", "bir form (giriş alanları ve gönder düğmesi) ve POST isteği"),
    (re.compile(r"liste|listele|tüm|tum|katalog|ara\b|arama|görüntüle|goruntule|panel", re.IGNORECASE), "GET", "API'den gelen kayıtları gösteren liste ya da tablo (GET isteği)"),
    (re.compile(r"sil\b|silme|kaldır", re.IGNORECASE), "DELETE", "her kayıt için çalışan sil düğmesi (DELETE isteği)"),
    (re.compile(r"güncelle|guncelle|düzenle|duzenle|profil|iade", re.IGNORECASE), "PUT", "düzenleme formu (PUT isteği)"),
    (re.compile(r"giriş|giris|login|oturum", re.IGNORECASE), "LOGIN", "kullanıcı adı ve şifre alanlı giriş formu"),
)


def page_file(name: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", name.lower().translate(str.maketrans("çğıöşüâî", "cgiosuai"))).strip("_") + ".html"


def _route(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path.rstrip("/"))


def missing_endpoints(spec: dict[str, Any], openapi: dict[str, Any]) -> list[dict[str, Any]]:
    have = {(method.upper(), _route(path)) for path, ops in openapi.get("paths", {}).items() for method in ops}
    return [e for e in spec.get("api_endpoints", []) if (str(e.get("method", "GET")).upper(), _route(str(e.get("path", "")))) not in have]


def sample_body(spec: dict[str, Any], entity: str) -> dict[str, Any]:
    found = next((e for e in spec.get("entities", []) if e.get("name") == entity), {})
    return {f["name"]: _SAMPLES.get(str(f.get("type", "string")).lower(), "deneme") for f in found.get("fields", [])}


def _ids(answer: Any) -> list[Any]:
    rows = answer if isinstance(answer, list) else next((v for v in answer.values() if isinstance(v, list)), [answer]) if isinstance(answer, dict) else []
    return [row.get("id") for row in rows if isinstance(row, dict)]


def _call(client: httpx.Client, spec: dict[str, Any], endpoint: dict[str, Any], made: dict[str, Any]) -> str:
    """"" when the endpoint behaves, else what is wrong with it."""
    method, entity = str(endpoint.get("method", "GET")).upper(), str(endpoint.get("entity") or "")
    path = re.sub(r"\{[^}]+\}", str(made.get(entity, 1)), str(endpoint.get("path", "")))
    body = sample_body(spec, entity) if method in ("POST", "PUT", "PATCH") else None
    try:
        answer = client.request(method, path, json=body)
    except httpx.HTTPError as exc:
        return f"{method} {path}: yanıt yok ({exc})"
    if answer.status_code >= 500 or (answer.status_code in (404, 405) and entity not in made):
        return f"{method} {path}: {answer.status_code}"
    try:
        data = answer.json()
    except ValueError:
        return ""
    ids = _ids(data)
    if method == "POST" and ids and ids[0] is not None:
        made[entity] = ids[0]
    if method == "GET" and ids and None in ids:
        return f"{method} {path}: kayıtlarda id alanı yok (sayfalar düzenleme ve silme yapamaz)"
    return ""


def called(url: str, spec: dict[str, Any]) -> list[str]:
    """Each endpoint called like a page would, creating first so that /{id} calls use a record that exists."""
    endpoints = sorted(spec.get("api_endpoints", []), key=lambda e: ("POST", "GET", "PUT", "PATCH", "DELETE").index(str(e.get("method", "GET")).upper())
                       if str(e.get("method", "GET")).upper() in ("POST", "GET", "PUT", "PATCH", "DELETE") else 9)
    made: dict[str, Any] = {}
    with httpx.Client(base_url=url, timeout=15) as client:
        return [fault for endpoint in endpoints if (fault := _call(client, spec, endpoint, made))]


def _code(answer: str, kind: str) -> str:
    blocks = _CODE_RE.findall(answer)
    text = max(blocks, key=len) if blocks else ""
    if kind == "python":
        try:
            compile(text, "main.py", "exec")
        except SyntaxError:
            return ""
    return text if kind == "python" or "<html" in text.lower() else ""


async def _ask(system: str, user: str, strong: bool = False) -> str:
    """The backend goes to the strongest installed coder model (a small one often cannot repair its own routes); pages to the fast one."""
    import app_craft
    import workspace_builder as wb

    if strong:
        return await app_craft.ask(await app_craft.model_for(None), system, user)
    return await wb._ollama_generate(await wb.pick_coder_model(None), system, user, num_predict=12000, temperature=0.15)


async def complete_backend(ws_dir: Path, spec: dict[str, Any], gaps: list[dict[str, Any]], faults: list[str]) -> bool:
    main = ws_dir / "backend" / "main.py"
    wanted = json.dumps(gaps, ensure_ascii=False) if gaps else "yok"
    import project_run

    log = project_run.logs(ws_dir.name)[-2500:] if faults else ""
    paths = "; ".join(f"{e.get('method')} {e.get('path')}" for e in spec.get("api_endpoints", []))
    ask = (f"Varlıklar: {json.dumps(spec.get('entities', []), ensure_ascii=False)}\nBulunması ZORUNLU uç noktalar (bu yazımla): {paths}\nEksik uç noktalar: {wanted}\nÇalışırken görülen hatalar: {'; '.join(faults) or 'yok'}\n"
           f"Sunucunun hata kaydı:\n{log or 'yok'}\n\n"
           f"Mevcut backend/main.py:\n```python\n{main.read_text(encoding='utf-8')}```")
    code = _code(await _ask(load_prompt("integrate_backend.txt"), ask, strong=True), "python")
    if code:
        main.write_text(code, encoding="utf-8", newline="\n")
    return bool(code)


def needs(page: dict[str, Any], related: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """(method, what must be on the page) for what this page is for and the API offers."""
    text = f"{page.get('name', '')} {page.get('description', '')}".replace("_", " ")
    methods = {str(e.get("method", "GET")).upper() for e in related}
    return [(method, said) for pattern, method, said in _PURPOSES if pattern.search(text) and (method in methods or method == "LOGIN")]


def page_gaps(html: str, wanted: list[tuple[str, str]]) -> list[str]:
    """What the page was meant to do but its code does not."""
    low = html.lower()
    has = {"POST": "<input" in low and "post" in low, "GET": "fetch(" in low, "DELETE": "delete" in low,
           "PUT": "put" in low and "<input" in low, "LOGIN": "<input" in low and "password" in low}
    return [said for method, said in wanted if not has.get(method, True)]


async def write_pages(ws_dir: Path, spec: dict[str, Any], drafts: dict[str, str], said: Callable[[str], None]) -> list[str]:
    """Every page of the specification under ui/, calling the API; the names of the pages written."""
    pages = spec.get("pages", [])
    nav = ", ".join(f"{p['name']} -> /ui/{page_file(p['name'])}" for p in pages)
    written = []
    for number, page in enumerate(pages, 1):
        said(f"Sayfa yazılıyor ({number}/{len(pages)}): {page['name']}")
        related = [e for e in spec.get("api_endpoints", []) if not page.get("entities") or e.get("entity") in page["entities"] or not e.get("entity")]
        draft = next((text for name, text in drafts.items() if page_file(page["name"]).removesuffix(".html") in name), next(iter(drafts.values()), ""))
        ask = (f"Uygulama: {spec.get('project_name', '')}: {spec.get('summary', '')}\nSayfa: {page['name']}: {page.get('description', '')}\n"
               f"Kullanacağı uç noktalar: {json.dumps(related, ensure_ascii=False)}\nVarlıklar: {json.dumps(spec.get('entities', []), ensure_ascii=False)}\n"
               f"Menü (her sayfada aynı): {nav}\n\nAjanın taslağı (görünüm için örnek):\n```html\n{draft[:6000]}```")
        wanted = needs(page, related)
        ask += "\n\nBu sayfada MUTLAKA olması gerekenler: " + ("; ".join(said for _, said in wanted) or "sayfanın amacına uygun içerik")
        html = ""
        for _try in range(3):
            html = _code(await _ask(load_prompt("integrate_page.txt"), ask), "html")
            if html and not (gaps := page_gaps(html, wanted)):
                break
            ask += f"\n\nÖnceki denemede eksik olanlar: {'; '.join(gaps) if html else 'tam bir HTML dosyası yoktu'}. Bunları ekleyerek baştan yaz."
        if html:
            (ws_dir / "ui" / page_file(page["name"])).write_text(html, encoding="utf-8", newline="\n")
            written.append(page_file(page["name"]))
    return written


def page_faults(url: str, ws_dir: Path) -> list[str]:
    """Each page opened in a real browser: errors, blank screens and buttons that do nothing."""
    import craft_check

    found = []
    for page in sorted((ws_dir / "ui").glob("*.html")):
        if page.name != "index.html" and (said := craft_check.problems(f"{url}/ui/{page.name}", "app")):
            found.append(f"{page.name}: {'; '.join(said)[:200]}")
    return found or ["Sayfaların hepsi tarayıcıda hatasız açıldı."]
