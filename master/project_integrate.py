"""The integration agent: the running app is checked against the specification and what is missing is written.

Every endpoint the specification lists is looked for in the running backend's own route list; missing ones are written by
the coder model into backend/main.py. Every page the specification lists is written by the model as a page that calls
those endpoints, with the agents' draft as its starting point. At the end each endpoint is called and each page is
opened in a real browser; what still fails is said, not hidden.
"""

from __future__ import annotations

import asyncio
import contextvars
import html as html_lib
import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

import ai_team
import api_paths
import build_clock
import page_flow
from page_checks import inline_text, missing_elements, undefined_calls, unset_data, wiped_children
from prompt_loader import load_prompt

_CODE_RE = re.compile(r"```(?:python|py|html)?\s*\n(.*?)```", re.DOTALL)
_SAMPLES = {"string": "deneme", "integer": 1, "number": 1.5, "boolean": True, "date": "2026-12-01", "datetime": "2026-12-01T10:00:00"}
REPAIRS = 3
# what a page is for, read from its name and description, and what that page must then contain
_PURPOSES = (
    (re.compile(r"ekle|ekleme|oluştur|olustur|yeni|kayıt ol|kayit ol|kayıt formu|form\b|başvuru|rezervasyon", re.IGNORECASE), "POST", "bir form (giriş alanları ve gönder düğmesi) ve POST isteği"),
    (re.compile(r"liste|listele|tüm|tum|katalog|ara\b|arama|görüntüle|goruntule|panel", re.IGNORECASE), "GET", "API'den gelen kayıtları gösteren liste ya da tablo (GET isteği)"),
    (re.compile(r"sil\b|silme|kaldır", re.IGNORECASE), "DELETE", "her kayıt için çalışan sil düğmesi (DELETE isteği)"),
    (re.compile(r"güncelle|guncelle|düzenle|duzenle|profil|iade", re.IGNORECASE), "PUT", "düzenleme formu (PUT isteği)"),
    (re.compile(r"giriş|giris|login|oturum", re.IGNORECASE), "LOGIN", "kullanıcı adı ve şifre alanlı giriş formu"),
)


def page_file(name: str) -> str:
    """The page's file: the one the document names ("Projects (index.html)" -> index.html), else made from its name."""
    if named := re.search(r"([A-Za-z0-9_-]+)\.html?\b", name):
        return named[1].lower() + ".html"
    return re.sub(r"[^a-z0-9_]+", "_", name.lower().translate(str.maketrans("çğıöşüâî", "cgiosuai"))).strip("_") + ".html"


def _route(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path.rstrip("/"))


def missing_endpoints(spec: dict[str, Any], openapi: dict[str, Any]) -> list[dict[str, Any]]:
    have = {(method.upper(), _route(path)) for path, ops in openapi.get("paths", {}).items() for method in ops}
    return [e for e in spec.get("api_endpoints", []) if (str(e.get("method", "GET")).upper(), _route(str(e.get("path", "")))) not in have]


def field_kind(kind: str) -> str:
    """integer, number, boolean, datetime, date or string, from whatever word the analysis used."""
    low = kind.lower()
    for words, name in ((("datetime", "timestamp", "zaman damgası"), "datetime"), (("int", "tam"), "integer"), (("float", "decimal", "double", "number", "ondal", "sayı", "sayi", "real", "para"), "number"),
                        (("bool", "evet", "mantık"), "boolean"), (("date", "tarih"), "date")):
        if any(word in low for word in words):
            return name
    return "string"


_SERVER_SET = re.compile(r"^(id|created(_at|_on)?|updated(_at|_on)?|(olusturul?ma|kayit|eklenme|guncellenme)_(tarihi|zamani))$", re.IGNORECASE)


def server_set(field: str) -> bool:
    """A field the server fills in itself (id, created_at, kayit_tarihi): a page never sends it, so the check does not either
    (a backend that demanded it from the client would refuse every real form)."""
    return bool(_SERVER_SET.match(field.strip()))


def sample_body(spec: dict[str, Any], entity: str, resource: str = "", made: dict[str, Any] | None = None) -> dict[str, Any]:
    """A valid record of the entity; endpoints often name no entity, so the path's resource (urunler for Ürün) or the only entity is used."""
    entities = spec.get("entities", [])
    found = (next((e for e in entities if resource and resource in {api_paths.plural(str(e.get("name", ""))), str(e.get("name", "")).lower() + "s", str(e.get("name", "")).lower() + "es"}), None)  # the path says which record: the analysis tagged every /api/tasks route "Project" in a live run
             or next((e for e in entities if e.get("name") == entity), None)
             or (entities[0] if len(entities) == 1 else {}))
    body = {f["name"]: _SAMPLES[field_kind(str(f.get("type", "string")))] for f in found.get("fields", []) if not server_set(str(f.get("name", "")))}
    for name in body:  # a reference to another record (ogretmen_id) points at one that exists
        stem = name[:-3] if name.endswith("_id") else ""
        if stem and (key := next((k for k in (made or {}) if k == api_paths.plural(stem) or k.startswith(stem)), None)):
            body[name] = made[key]
    return body


def seeded(url: str, spec: dict[str, Any]) -> list[str]:
    """Lists that are not empty right after the app starts on an empty database: the code adds sample records by itself."""
    found = []
    with httpx.Client(base_url=url, timeout=15) as client:
        for endpoint in spec.get("api_endpoints", []):
            path = str(endpoint.get("path", ""))
            if str(endpoint.get("method", "GET")).upper() == "GET" and "{" not in path:
                try:
                    reply = client.get(path)
                    answer = reply.json()
                except (httpx.HTTPError, ValueError):
                    continue
                if reply.status_code >= 300:  # an error body (422 detail lists) holds no records
                    continue
                # a list, or the list inside {"items": [...]}; {"items": null} or {} is an empty list, not a record
                rows = answer if isinstance(answer, list) else next((v for v in answer.values() if isinstance(v, list)), []) if isinstance(answer, dict) else []
                if rows:
                    found.append(f"GET {path}: boş veritabanında {len(rows)} kayıt dönüyor; kod başlangıçta kendiliğinden örnek kayıt ekliyor, bunu kaldır")
    return found


def _ids(answer: Any) -> list[Any]:
    rows = answer if isinstance(answer, list) else next((v for v in answer.values() if isinstance(v, list)), [answer]) if isinstance(answer, dict) else []
    return [row.get("id") for row in rows if isinstance(row, dict)]


def _same(sent: Any, got: Any) -> bool:
    if isinstance(sent, (int, float)) and isinstance(got, (int, float)):
        return abs(float(sent) - float(got)) < 1e-6
    return str(sent).strip().lower() == str(got).strip().lower() or str(sent)[:10] == str(got)[:10]  # dates may come back with a time


def _dropped(body: dict[str, Any], answer: Any) -> list[str]:
    """Fields sent that the created record does not give back as sent ('sorumlu (yok)', 'durum: yapiliyor -> beklemede'). Only
    judged when the answer is the record itself (it repeats at least one field)."""
    record = answer if isinstance(answer, dict) else {}
    if not any(key in record for key in body):
        return []
    return [f"{key} (yok)" if key not in record else f"{key}: {body[key]!r} gönderildi, {record[key]!r} döndü"
            for key in body if key != "id" and (key not in record or not _same(body[key], record[key]))]  # the server numbers the records itself


def _call(client: httpx.Client, spec: dict[str, Any], endpoint: dict[str, Any], made: dict[str, Any]) -> str:
    """"" when the endpoint behaves, else what is wrong with it."""
    method, entity = str(endpoint.get("method", "GET")).upper(), str(endpoint.get("entity") or "")
    resource = (re.findall(r"^/api/([^/{}]+)", str(endpoint.get("path", ""))) or [entity])[0]
    path = re.sub(r"\{[^}]+\}", str(made.get(resource, 1)), str(endpoint.get("path", "")))
    body = sample_body(spec, entity, resource, made) if method in ("POST", "PUT", "PATCH") else None
    try:
        answer = client.request(method, path, json=body, timeout=90 if re.search(r"\}/\w", str(endpoint.get('path', ''))) else 15)  # an action may wait for a model
    except httpx.HTTPError as exc:
        return f"{method} {path}: yanıt yok ({exc})"
    if answer.status_code >= 500 or (answer.status_code in (404, 405) and resource not in made):
        return f"{method} {path}: {answer.status_code}"
    if body is not None and answer.status_code >= 400 and answer.status_code != 409 and not re.search(r"zaten|already|exist|mevcut|duplicate|kayıtlı", answer.text, re.IGNORECASE):  # a page (409: a unique field was already used; the fields themselves were taken) sends the specification's fields; the API must take them
        return (f"{method} {path}: {answer.status_code}; şartnamedeki alanlarla gönderilen gövde {json.dumps(body, ensure_ascii=False)} reddedildi: "
                f"{answer.text[:400]}. Arka uç tam olarak bu alan adlarını kabul etmeli ve aynı adlarla döndürmeli.")
    try:
        data = answer.json()
    except ValueError:
        return ""
    ids = _ids(data)
    if method == "POST" and ids and ids[0] is not None:
        made[resource] = ids[0]
        if lost := _dropped(body or {}, data):
            return (f"{method} {path}: kayıt oluştu ama şartnamedeki alanlar saklanmıyor ya da gönderilen değer yerine başka değer dönüyor: {', '.join(lost)}. "
                    "Model, tablo ve yanıt bu alanların hepsini gönderilen değerleriyle tutmalı.")
    if method == "GET" and ids and None in ids:
        return f"{method} {path}: kayıtlarda id alanı yok (sayfalar düzenleme ve silme yapamaz)"
    return ""


def called(url: str, spec: dict[str, Any], contract: bool = False) -> list[str]:
    """Each endpoint called like a page would, creating first so that /{id} calls use a record that exists."""
    entities = spec.get("entities", [])
    by_resource = {api_paths.plural(str(x.get("name", ""))): x for x in entities}

    def depth(entity: dict[str, Any], seen: tuple[str, ...] = ()) -> int:  # how many records must exist before this one can be made
        out = 0
        for f in entity.get("fields", []):
            name = str(f.get("name", ""))
            target = by_resource.get(api_paths.plural(name[:-3])) if name.endswith("_id") else None
            if target is not None and target.get("name") not in seen and target is not entity:
                out = max(out, 1 + depth(target, (*seen, str(entity.get("name")))))
        return out

    def refs(e: dict[str, Any]) -> int:  # records that point at others are created after the ones they point at
        resource = str(e.get("path", "")).removeprefix("/api/").split("/")[0]
        found = next((x for x in entities if x.get("name") == e.get("entity")), None) or by_resource.get(resource) or {}
        return depth(found)

    order = ("POST", "GET", "PUT", "PATCH", "DELETE")
    endpoints = sorted(spec.get("api_endpoints", []), key=lambda e: (order.index(str(e.get("method", "GET")).upper())
                       if str(e.get("method", "GET")).upper() in order else 9, refs(e) if str(e.get("method", "GET")).upper() == "POST" else 0))
    made: dict[str, Any] = {}
    with httpx.Client(base_url=url, timeout=15) as client:
        found = [fault for endpoint in endpoints if (fault := _call(client, spec, endpoint, made))]
        if contract and spec.get("contract"):  # the document's own status codes, keys and messages (Düzelt / conform rounds)
            import contract_probe

            found += contract_probe.faults(client, spec["contract"], spec, sample_body)
        return found


def _code(answer: str, kind: str) -> str:
    blocks = _CODE_RE.findall(answer)
    text = max(blocks, key=len) if blocks else ""
    if kind == "python":
        try:
            compile(text, "main.py", "exec")
        except SyntaxError:
            return ""
    return text if kind == "python" or "<html" in text.lower() else ""


def _repair_model() -> str:
    """Repairs favour speed over polish: the small coder model that also writes the pages fits the graphics card whole, so the
    machine neither swaps models nor offloads layers (the 35B model took five minutes for one repair)."""
    have = ai_team.installed()
    wanted = os.environ.get("TEAM_REVISE_MODEL", "") if REQUESTED.get() else ""  # a larger model only when asked for: a 14B
    if wanted in have:  # model does not fit an 8 GB card, runs half on the processor and stalls the master
        return wanted
    chosen = os.environ.get("TEAM_REPAIR_MODEL", "qwen2.5-coder:7b")
    return chosen if chosen in have else ai_team.model("backend")


async def _ask(system: str, user: str, strong: bool = False) -> str:
    """The backend goes to the team's backend developer, pages to its frontend developer (ai_team: by exam scores, else strongest first); a page that failed in the browser is rewritten by the strong model."""
    import app_craft
    import workspace_builder as wb

    if strong:
        return await app_craft.ask(await asyncio.to_thread(_repair_model), system, user)
    try:  # a page that takes longer than this is not worth waiting for; the caller tries again or the platform writes the page
        return await asyncio.wait_for(wb._ollama_generate(await asyncio.to_thread(ai_team.model, "frontend"), system, user, num_predict=5000, temperature=0.15), _PAGE_ASK_S)
    except TimeoutError:
        return ""


async def complete_backend(ws_dir: Path, spec: dict[str, Any], gaps: list[dict[str, Any]], faults: list[str]) -> bool:
    main = ws_dir / "backend" / "main.py"
    wanted = json.dumps(gaps, ensure_ascii=False) if gaps else "yok"
    import project_run

    log = project_run.logs(ws_dir.name)[-2500:] if faults else ""
    paths = "; ".join(f"{e.get('method')} {e.get('path')}" for e in spec.get("api_endpoints", []))
    import doc_checks
    import workspace_builder as wb

    asked = doc_checks.for_model(str(wb.load_workspace_meta(ws_dir).get("document") or ""))
    ask = (f"Kullanıcının isteği (istenen kitaplık ve özellikleri buradan al):\n{asked or 'yok'}\n\nVarlıklar: {json.dumps(spec.get('entities', []), ensure_ascii=False)}\nBulunması ZORUNLU uç noktalar (bu yazımla): {paths}\nEksik uç noktalar: {wanted}\nÇalışırken görülen hatalar: {'; '.join(faults) or 'yok'}\n"
           f"Sunucunun hata kaydı:\n{log or 'yok'}\n\n"
           f"Mevcut backend/main.py:\n```python\n{main.read_text(encoding='utf-8')}```")
    # one repair in a build may not use the time the pages and their checks need; a change the user asked for ("Düzelt") is
    # what the user waits for, so the model gets longer (a 14B model on an 8 GB card needs about five minutes)
    if REQUESTED.get():
        limit = max(90.0, min(float(_REVISE_S), build_clock.left() - 120))
    else:
        limit = max(90.0, min(float(_REPAIR_S), build_clock.left() - 450))
    try:
        answer = await asyncio.wait_for(_ask(load_prompt("integrate_backend.txt"), ask, strong=True), limit)
    except TimeoutError:
        return False  # the backend as it is stays
    code = _code(answer, "python")
    if code and REQUESTED.get():
        code = spliced(main.read_text(encoding="utf-8"), code, " ".join(faults)) or code
    if code:
        main.write_text(code, encoding="utf-8", newline="\n")
    return bool(code)


def spliced(old: str, new: str, wish: str) -> str:
    """A change the user asked for names the functions to change ("create_task fonksiyonunu ..."); a small model rewrites the
    whole file and breaks what it was not asked to touch. Only the named functions are taken from its answer, together with
    what they need (imports, models and helpers the old file lacks); everything else stays as it was. Empty when the wish
    names none, or the result does not compile (the whole answer is then used as before)."""
    import ast

    try:
        old_tree, new_tree = ast.parse(old), ast.parse(new)
    except SyntaxError:
        return ""
    old_defs = {n.name: n for n in old_tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)}
    new_defs = {n.name: n for n in new_tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)}
    named = [n for n in old_defs if n in new_defs and re.search(rf"\b{re.escape(n)}\b", wish)]
    if not named:
        return ""

    def span(node: ast.AST, text: str) -> tuple[int, int]:
        first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
        return first - 1, node.end_lineno

    old_lines, new_lines = old.splitlines(keepends=True), new.splitlines(keepends=True)
    edits = []
    for name in named:
        a, b = span(old_defs[name], old)
        c, d = span(new_defs[name], new)
        edits.append((a, b, "".join(new_lines[c:d])))
    out = old_lines[:]
    for a, b, text in sorted(edits, reverse=True):
        out[a:b] = [text]
    merged = "".join(out)
    old_names = {n.name for n in old_tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)}
    extra = [n for n in new_tree.body if isinstance(n, ast.ClassDef) and n.name not in old_names]
    old_imports = {ast.unparse(n) for n in old_tree.body if isinstance(n, ast.Import | ast.ImportFrom)}
    imports = [ast.unparse(n) for n in new_tree.body if isinstance(n, ast.Import | ast.ImportFrom) and ast.unparse(n) not in old_imports]
    if imports or extra:
        at = max((n.end_lineno for n in old_tree.body if isinstance(n, ast.Import | ast.ImportFrom)), default=0)
        lines = merged.splitlines(keepends=True)
        added = [i + "\n" for i in imports] + ["\n" + "".join(new_lines[span(n, new)[0]:span(n, new)[1]]) + "\n" for n in extra]
        lines[at:at] = added
        merged = "".join(lines)
    try:
        ast.parse(merged)
    except SyntaxError:
        return ""
    return merged


def needs(page: dict[str, Any], related: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """(method, what must be on the page) for what this page is for and the API offers."""
    text = f"{page.get('name', '')} {page.get('description', '')}".replace("_", " ")
    methods = {str(e.get("method", "GET")).upper() for e in related}
    found = [(method, said) for pattern, method, said in _PURPOSES if pattern.search(text) and (method in methods or method == "LOGIN")]
    return found + _actions(text, related)


def _actions(text: str, related: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Endpoints beyond plain records (/api/notlar/{id}/ozet) that the page's description names ("özetleme"): the page must
    call them from a button. Returned as (path, what must be on the page)."""
    import decompose

    words = " ".join(decompose.slug(word) for word in text.split())
    out = []
    for endpoint in related:
        path = str(endpoint.get("path", ""))
        last = path.rstrip("/").rsplit("/", 1)[-1]
        if path.count("/") < 3 or "{" in last or len(last) < 3:
            continue
        stem = decompose.slug(last)[:4]
        if re.search(rf"\b{re.escape(stem)}", words):
            out.append((path, f"'{last}' işlemi: her kayıtta onu başlatan bir düğme, {endpoint.get('method', 'POST')} {path} çağrısı ve dönen sonucun sayfada gösterilmesi"))
    return out


_FETCHED = re.compile(r"""fetch\(\s*[`'"](/api/[^`'"?]*)""")
_LOOKED_UP = re.compile(r"getElementById\(\s*['\"]([\w-]+)['\"]\s*\)")
_HAS_ID = re.compile(r"""\bid\s*=\s*['"]([\w-]+)['"]|\.id\s*=\s*['"]([\w-]+)['"]""")


def unknown_calls(html: str, paths: list[str]) -> list[str]:
    """API addresses the page fetches that the specification does not have."""
    known = [re.compile("^" + re.sub(r"\\\{[^}]*\\\}", "[^/]+", re.escape(path)) + "/?$") for path in paths]
    called = {re.sub(r"\$\{[^}]*\}", "1", url) for url in _FETCHED.findall(html)}
    return sorted(url for url in called if not any(k.match(url) for k in known))


_FETCH_CALL = re.compile(r"""fetch\(\s*([`'"])(/(?!ui/)[^`'"]*)\1\s*(\)|,\s*\{(?:[^{}]|\{[^{}]*\})*\})""")


def wrong_methods(html: str, endpoints: list[dict[str, Any]]) -> list[str]:
    """fetch() calls whose method is not one the specification gives that address ('GET /api/notlar/1/ozet, şartname: POST')."""
    out = []
    for _quote, url, options in _FETCH_CALL.findall(html):
        address = re.sub(r"\$\{[^}]*\}", "1", url.split("?")[0])
        used = (re.findall(r"""method\s*:\s*['"`](\w+)""", options) or ["GET"])[0].upper()
        allowed = {str(e.get("method", "GET")).upper() for e in endpoints
                   if re.fullmatch(re.sub(r"\\\{[^}]*\\\}", "[^/]+", re.escape(str(e.get("path", "")))) + "/?", address)}
        if allowed and used not in allowed:
            out.append(f"fetch('{url}') {used} ile çağrılıyor ama şartnamede bu adres {'/'.join(sorted(allowed))}; fetch'e method: '{sorted(allowed)[0]}' ver")
    return out


def page_gaps(html: str, wanted: list[tuple[str, str]], paths: list[str] | None = None) -> list[str]:
    """What the page was meant to do but its code does not."""
    low = html.lower()
    has = {"POST": "<input" in low and "post" in low, "GET": "fetch(" in low, "DELETE": "delete" in low,
           "PUT": "put" in low and "<input" in low, "LOGIN": "<input" in low and "password" in low}
    if paths and (strange := unknown_calls(html, paths)):
        return [f"sayfa şartnamede olmayan uçları çağırıyor: {', '.join(strange[:5])}; yalnız şunları kullan: {', '.join(paths)}"]
    if paths:  # a list is read from the API: a GET fetch of an address without {id}
        lists = {form for path in paths if "{" not in path for form in (path, path.removeprefix("/api"))}  # services in other languages have no /api
        has["GET"] = any(url.split("?")[0].rstrip("/") in lists and ("method" not in options.lower() or re.search(r"""method\s*:\s*['"`]get""", options, re.I))
                         for _q, url, options in _FETCH_CALL.findall(html))
    if "localstorage" in low and paths:
        return ["kayıtlar localStorage'da tutuluyor; kayıtları yalnız API'den oku ve API'ye yaz, localStorage kullanma"]
    lost = sorted(set(_LOOKED_UP.findall(html)) - {a or b for a, b in _HAS_ID.findall(html)})
    for method, _said in wanted:  # an action endpoint: every fixed part of its path is in the page's code
        if method.startswith("/"):
            has[method] = all(part in html for part in re.split(r"\{[^}]*\}", method.removeprefix("/api")) if part.strip("/"))
    unknown = undefined_calls(html)
    return ([said for method, said in wanted if not has.get(method, True)] + ([f"JavaScript şu id'leri arıyor ama sayfada böyle öğe yok: {', '.join(lost[:6])}"] if lost else [])
            + ([f"şu fonksiyonlar çağrılıyor ama hiç tanımlanmamış: {', '.join(unknown[:6])}; ya tanımla ya da çağrıyı ve düğmesini kaldır"] if unknown else [])
            + ([f"kod öğeleri [data-{', data-'.join(unset)}] ile arıyor ama hiçbir öğeye bu öznitelik verilmiyor; öğeyi oluştururken ver (ör. kart.dataset.id = kayit.id)"] if (unset := unset_data(html)) else [])
            + ([f"şu öğeler innerHTML ile yeniden yazılan bir kabın içinde ama kod onları sonra arıyor: {', '.join(wiped)}; listeyi ayrı bir iç öğeye çiz, boş mesajı kabın dışına koy"] if (wiped := wiped_children(html)) else [])
            + ([f"kod şu kimlikli öğeleri arıyor ama sayfada böyle öğe yok (sonuç null olup hata verir): {', '.join(absent)}; öğeyi sayfaya ekle ya da aramayı kaldır"] if (absent := missing_elements(html)) else [])
            + (["onclick gibi satır içi işleyicilere kaydın metni gömülmüş ('${...}'); metinde tırnak ya da satır sonu olunca sayfanın betiği bozulur: işleyiciye yalnız kimliği ver, metni listeden/DOM'dan oku"] if inline_text(html) else []))


def design_gaps(html: str, spec: dict[str, Any]) -> list[str]:
    """A page that uses none of the document's colors ignored its design section."""
    import doc_checks

    colors = doc_checks.palette(spec.get("design", ""))
    used = [c for c in colors if c.lower() in html.lower()]
    if colors and len(used) < min(3, len(colors)):
        return [f"belgedeki renk paleti kullanılmamış (en az şunlar CSS'te olmalı: {', '.join(colors[:6])})"]
    return []


def _platform_page(spec: dict[str, Any], page: dict[str, Any], pages: list[dict[str, Any]]) -> str:
    """The page the platform builds from the specification (form, list, edit, delete); no model is asked."""
    import crud_page

    menu = " ".join(f'<a href="/ui/{page_file(p["name"])}">{html_lib.escape(p["name"])}</a>' for p in pages)
    return crud_page.page(spec, page["name"], page.get("entities") or [], menu)


async def _page_html(ask: str, wanted: list, spec: dict[str, Any], page: dict[str, Any], *, strong: bool) -> tuple[str, bool]:
    """The model's page and whether it has everything it needs; a rewrite (strong) gets a second try."""
    html, ok = "", False
    for _try in range(2 if strong else 1):  # a page still wrong after its first try is written by the platform, which is quicker than asking again
        html = apostrophes(_code(await _ask(load_prompt("integrate_page.txt"), ask, strong=strong), "html"))
        gaps = page_gaps(html, wanted, sorted({str(e.get("path")) for e in spec.get("api_endpoints", [])})) + wrong_methods(html, spec.get("api_endpoints", [])) + form_gaps(html, wanted, spec, page) + design_gaps(html, spec) if html else []
        ok = bool(html) and not gaps
        if ok or (html and not build_clock.allows(240)):  # right, or out of time: the page as it is
            break
        ask += f"\n\nÖnceki denemede eksik olanlar: {'; '.join(gaps) if html else 'tam bir HTML dosyası yoktu'}. Bunları ekleyerek baştan yaz."
    return html, ok


async def write_pages(ws_dir: Path, spec: dict[str, Any], drafts: dict[str, str], said: Callable[[str], None], failed: dict[str, str] | None = None, fallen: list[str] | None = None) -> list[str]:  # noqa: PLR0913, RUF100
    """Every page of the specification under ui/, calling the API (with `failed`, only those pages, told what went wrong); the names written."""
    pages = [p for p in spec.get("pages", []) if failed is None or page_file(p["name"]) in failed]
    nav = ", ".join(f"{p['name']} -> /ui/{page_file(p['name'])}" for p in pages)
    written = []
    for number, page in enumerate(pages, 1):
        if failed is None and not build_clock.allows(_PAGE_RESERVE_S):  # out of time: the platform writes the page from the specification, no model call
            (ws_dir / "ui" / page_file(page["name"])).write_text(_platform_page(spec, page, pages), encoding="utf-8", newline="\n")
            written.append(page_file(page["name"]))
            if fallen is not None:
                fallen.append(page_file(page["name"]))
            continue
        said(f"Sayfa yazılıyor ({number}/{len(pages)}): {page['name']}")
        related = [e for e in spec.get("api_endpoints", []) if not page.get("entities") or e.get("entity") in page["entities"] or not e.get("entity")]
        draft = next((text for name, text in drafts.items() if page_file(page["name"]).removesuffix(".html") in name), next(iter(drafts.values()), ""))
        if failed and (ws_dir / "ui" / page_file(page["name"])).is_file():  # the version that failed is the one to fix
            draft = (ws_dir / "ui" / page_file(page["name"])).read_text(encoding="utf-8")
        ask = (f"Uygulama: {spec.get('project_name', '')}: {spec.get('summary', '')}\nSayfa: {page['name']}: {page.get('description', '')}\n"
               f"Kullanacağı uç noktalar: {json.dumps(related, ensure_ascii=False)}\nVarlıklar: {json.dumps(spec.get('entities', []), ensure_ascii=False)}\n"
               f"Menü (her sayfada aynı): {nav}\n\nAjanın taslağı (görünüm için örnek):\n```html\n{draft[:6000]}```")
        if failed:
            ask += f"\n\nYukarıdaki taslak sayfanın şu anki hali. Değiştirilmesi gerekenler: {failed[page_file(page['name'])]}. Bunları yap, çalışan kısımları koru ve sayfanın tamamını yaz."
        if spec.get("design"):
            ask += ("\n\nBelgedeki tasarım (renk kodlarını, yazı tipini ve düzeni BİREBİR kullan; CSS'i sayfanın <style> "
                    f"bölümüne yaz):\n{spec['design']}")
        wanted = needs(page, related)
        ask += "\n\nBu sayfada MUTLAKA olması gerekenler: " + ("; ".join(said for _, said in wanted) or "sayfanın amacına uygun içerik")
        html, ok = await _page_html(ask, wanted, spec, page, strong=failed is not None)
        if failed is None and not ok:
            html = _platform_page(spec, page, pages)
            if fallen is not None:
                fallen.append(page_file(page["name"]))
        if html:
            html = html.replace("</head>", _NARROW + "</head>", 1)
            html = re.sub(r'<input(?![^>]*\bstep=)([^>]*\btype=["\']number["\'])', r'<input step="any"\1', html)
            (ws_dir / "ui" / page_file(page["name"])).write_text(html, encoding="utf-8", newline="\n")
            written.append(page_file(page["name"]))
    mend_links(ws_dir / "ui")
    return written


_LOCAL = re.compile(r'''(href=|src=|)(["'`])(?!https?:|//|#|data:|mailto:|javascript:|/api/)([\w./-]+?\.html)([^"'`\s]*)\2''')  # attributes and strings in scripts
_STYLESHEET = re.compile(r'''<link\b[^>]*\bhref=["'](?!https?:|//)([^"'?#]+)[^"']*["'][^>]*>''', re.IGNORECASE)


def form_gaps(html: str, wanted: list[tuple[str, str]], spec: dict[str, Any], page: dict[str, Any]) -> list[str]:
    """A form page must send every required field of its entity under the specification's name."""
    if not any(method == "POST" for method, _ in wanted):
        return []
    names = set(page.get("entities") or [])
    fields = [str(f.get("name")) for e in spec.get("entities", []) if not names or e.get("name") in names
              for f in e.get("fields", []) if f.get("required", True) and f.get("name") and f.get("name") != "id"]
    missing = [name for name in dict.fromkeys(fields) if not re.search(rf"\b{re.escape(name)}\b", html)]
    return [f"formda şartnamedeki şu alanlar yok ya da başka adla gönderiliyor: {', '.join(missing)}; formda tam bu adlarla alan olmalı ve JSON bu adlarla gönderilmeli"] if missing else []


def form_fields(page: Path) -> str:
    """The keys a page's script sends ('sorumlu, durum, ...'), read from `key: ...value` pairs and input names."""
    html = page.read_text(encoding="utf-8") if page.is_file() else ""
    keys = re.findall(r"\b(\w+)\s*:\s*[\w.$]+(?:\([^()]*\))?(?:\.\w+)*\.value\b", html) + re.findall(r'''\bname=["'](\w+)["']''', html)
    return ", ".join(dict.fromkeys(keys)) or "bilinmiyor"


_SCRIPT = re.compile(r"(<script\b[^>]*>)(.*?)(</script>)", re.DOTALL | re.IGNORECASE)
_SUFFIX = re.compile(r"(?<=[A-Za-zÇĞİÖŞÜçğıöşü0-9])'(?=[a-zçğıöşü]{1,6}\b)")


def apostrophes(html: str) -> str:
    """'API'den veri alınamadı' ends the JavaScript string at the Turkish suffix's apostrophe and breaks the whole script.
    In scripts a letter, an apostrophe and a short lower-case suffix (API'den, Ali'nin) is always text, so the apostrophe
    becomes the typographic one, which no string ends at."""
    return _SCRIPT.sub(lambda m: m[1] + _SUFFIX.sub(chr(0x2019), m[2]) + m[3], html)


_HANDLER = re.compile(r"""\bon[a-z]+\s*=\s*\\?["']\s*(?:return\s+)?([A-Za-z_$][\w$]*)\s*\(""")


def reachable(html: str) -> str:
    """onclick="deleteRecord(3)" reaches only global functions, but models often declare them inside DOMContentLoaded. Each
    function an inline handler calls is declared as window.name = function name(...), which works at any depth."""
    for name in sorted(set(_HANDLER.findall(html))):
        if f"window.{name} =" in html or f"window.{name}=" in html:
            continue
        html = re.sub(rf"(?<![.\w$])((?:async\s+)?function\s+{re.escape(name)}\s*\()", rf"window.{name} = \1", html, count=1)
    return html


def plain(html: str) -> bool:
    """A page with hardly any look of its own: no stylesheet, no CSS framework and under 1500 characters of CSS."""
    low = html.lower()
    own = sum(len(block) for block in re.findall(r"<style[^>]*>(.*?)</style>", low, re.DOTALL))
    return "stylesheet" not in low and "tailwind" not in low and "bootstrap" not in low and own < 1500


def _with_shared_look(ui: Path, fixed: str) -> str:
    """The shared look first, the page's own style over it."""
    if not (head := re.search(r"<head[^>]*>", fixed, re.IGNORECASE)):
        return fixed
    if not (ui / "style.css").exists():
        (ui / "style.css").write_text(load_prompt("page_style.css.txt"), encoding="utf-8", newline="\n")
    return fixed[:head.end()] + '<link rel="stylesheet" href="style.css">' + fixed[head.end():]


def _page_keys(pages: set[str], key: Callable[[str], str]) -> dict[str, str]:
    """Page names by their simplified form; randevu_listesi.html also answers to randevu_listesi_sayfasi when it is the one page the name starts."""
    by_key = {key(name): name for name in pages}
    for name in list(by_key):
        for short in {re.sub(r"(sayfasi|sayfa|page)$", "", name)} - {name}:
            if short and sum(other.startswith(short) for other in by_key) == 1:
                by_key.setdefault(short, by_key[name])
    return by_key


def mend_links(ui: Path) -> int:
    """Links between the pages point at files that exist: gorev-ekleme.html becomes gorev_ekleme.html, and a stylesheet no
    page has (style.css) is dropped instead of answering 404. Needs no model; the number of links changed."""
    pages = {p.name for p in ui.glob("*.html")}
    key = lambda name: re.sub(r"[^a-z0-9]", "", name.lower().removesuffix(".html"))  # noqa: E731
    by_key = _page_keys(pages, key)
    changed = 0
    for page in ui.glob("*.html"):
        html = page.read_text(encoding="utf-8")

        def mend(m: re.Match[str]) -> str:
            nonlocal changed
            target = m[3].removeprefix("./").removeprefix("/ui/").removeprefix("ui/")
            if target in pages or (ui / target).exists() or key(target) not in by_key:
                return m[0]
            changed += 1
            return f"{m[1]}{m[2]}{by_key[key(target)]}{m[4]}{m[2]}"

        def drop(m: re.Match[str]) -> str:
            nonlocal changed
            target = m[1].removeprefix("./").removeprefix("/ui/").removeprefix("ui/")
            if "stylesheet" not in m[0].lower() or (ui / target).exists():
                return m[0]
            changed += 1
            if target.endswith(".css") and "/" not in target:  # the shared look the pages expected is written for them
                (ui / target).write_text(load_prompt("page_style.css.txt"), encoding="utf-8", newline="\n")
                return m[0]
            return ""

        fixed = _STYLESHEET.sub(drop, _LOCAL.sub(mend, reachable(apostrophes(html))))
        bare = html.replace(_NARROW, "").lower()
        fixed_before = fixed
        fixed = _with_shared_look(ui, fixed) if plain(bare) else fixed
        changed += fixed != fixed_before
        if _LISTS not in fixed and (head := re.search(r"<head[^>]*>", fixed, re.IGNORECASE)):  # an older copy is replaced
            fixed = re.sub(r"<script data-lists[^>]*>.*?</script>", "", fixed, flags=re.DOTALL)
            head = re.search(r"<head[^>]*>", fixed, re.IGNORECASE)
            fixed = fixed[:head.end()] + _LISTS + fixed[head.end():] if head else fixed
            changed += 1
        if fixed != html:
            page.write_text(fixed, encoding="utf-8", newline="\n")
    return changed


# An API answers a list as [...] or as {"items": [...]}, and a page may expect either. Both work: the list read from the
# answer is an array that also has .items (itself) and the answer's other keys.
_LISTS = ("<script data-lists=\"2\">(function(){const json=Response.prototype.json;Response.prototype.json=async function(){"
          "const d=await json.call(this);if(Array.isArray(d)){if(!('items' in d))d.items=d;return d;}"
          "if(d&&typeof d==='object'&&Array.isArray(d.items)){"
          "const a=d.items;for(const k of Object.keys(d)){if(k!=='items'&&!(k in a))a[k]=d[k];}a.items=a;return a;}return d;};})();</script>")
_NARROW = ("<style>*,*::before,*::after{box-sizing:border-box}img,input,select,textarea,button{max-width:100%}"
           "@media (max-width:600px){table{display:block;overflow-x:auto;max-width:100%}}</style>")


def failing_pages(notes: list[str]) -> dict[str, str]:
    """page file -> what failed, from page_faults' lines."""
    return {line.split(":", 1)[0]: line.split(":", 1)[1].strip() for line in notes if re.match(r"^[\w-]+\.html:", line)}


_PAGE_ASK_S = 170  # the longest one page may take to write
_REPAIR_S = 180  # the longest one backend repair by the strong model may take
_REVISE_S = int(os.environ.get("TEAM_REVISE_S", "600"))  # the longest a requested change may take
REQUESTED: contextvars.ContextVar[bool] = contextvars.ContextVar("requested_change", default=False)  # set while a "Düzelt" request runs
_PAGE_S = 60  # a page that keeps the browser busy longer than this is broken (an endless loop, a crash)
_PAGE_RESERVE_S = 330  # a page is written by the model only while this much of the budget is left (its checks still follow)
_ONE_PAGE = "import craft_check, json, sys; print('\\n' + json.dumps(craft_check.problems(sys.argv[1], 'app')))"


def _in_child(args: list[str], seconds: int) -> list[str] | None:
    """A browser check in a process of its own, so a page that crashes or freezes the browser cannot stop the build; None if it hung."""
    import subprocess
    import sys
    import tempfile

    import psutil

    with tempfile.TemporaryFile() as out:
        child = subprocess.Popen([sys.executable, *args], cwd=Path(__file__).parent, stdout=out, stderr=subprocess.STDOUT,  # noqa: S603, RUF100  this interpreter, own script
                                 env={**os.environ, "PYTHONUTF8": "1"})
        try:
            child.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            family = [*psutil.Process(child.pid).children(recursive=True), psutil.Process(child.pid)]
            for member in family:
                member.kill()
            psutil.wait_procs(family, timeout=10)
            return None
        out.seek(0)
        text = out.read().decode("utf-8", errors="replace")
    try:
        return json.loads(text.strip().splitlines()[-1]) or []
    except (ValueError, IndexError):
        return [f"tarayıcı denetimi çöktü: {text[-200:]}"] if child.returncode else []


def _page_problems(address: str) -> list[str]:
    said = _in_child(["-c", _ONE_PAGE, address], _PAGE_S)
    if said is None:  # a loaded computer (a large model in memory) can be slow to start the browser; a page that really loops hangs again
        said = _in_child(["-c", _ONE_PAGE, address], _PAGE_S)
    return [f"sayfa tarayıcıda {_PAGE_S} saniyede bitmedi: donuyor ya da çöküyor (sonsuz döngü, sürekli yenileme ya da aşırı bellek)"] if said is None else said


def page_faults(url: str, ws_dir: Path, endpoints: list[dict[str, Any]] | None = None) -> list[str]:
    """Each page opened in a real browser (errors, blank screens, dead buttons), then the pages used together: a record saved
    from one page's form must show on the app's pages and its delete button must remove it."""
    found: dict[str, list[str]] = {}
    names = sorted(p.name for p in (ws_dir / "ui").glob("*.html") if p.name != "index.html")
    for name in names:
        if endpoints and (wrong := wrong_methods((ws_dir / "ui" / name).read_text(encoding="utf-8"), endpoints)):
            found.setdefault(name, []).append("; ".join(wrong))
        if unknown := undefined_calls((ws_dir / "ui" / name).read_text(encoding="utf-8")):
            found.setdefault(name, []).append(f"şu fonksiyonlar çağrılıyor ama hiç tanımlanmamış: {', '.join(unknown[:6])}; tanımla ya da çağrıyı ve düğmesini kaldır")
        if unset := unset_data((ws_dir / "ui" / name).read_text(encoding="utf-8")):
            found.setdefault(name, []).append(f"kod öğeleri [data-{', data-'.join(unset)}] ile arıyor ama hiçbir öğeye bu öznitelik verilmiyor; öğeyi oluştururken ver (ör. kart.dataset.id = kayit.id)")
        if wiped := wiped_children((ws_dir / "ui" / name).read_text(encoding="utf-8")):
            found.setdefault(name, []).append(f"şu öğeler innerHTML ile yeniden yazılan bir kabın içinde ama kod onları sonra arıyor: {', '.join(wiped)}; listeyi ayrı bir iç öğeye çiz, boş mesajı kabın dışına koy")
        if absent := missing_elements((ws_dir / "ui" / name).read_text(encoding="utf-8")):
            found.setdefault(name, []).append(f"kod şu kimlikli öğeleri arıyor ama sayfada böyle öğe yok (sonuç null olup hata verir): {', '.join(absent)}; öğeyi sayfaya ekle ya da aramayı kaldır")
        if inline_text((ws_dir / "ui" / name).read_text(encoding="utf-8")):
            found.setdefault(name, []).append("onclick gibi satır içi işleyicilere kaydın metni gömülmüş ('${...}'); metinde tırnak ya da satır sonu olunca sayfanın betiği bozulur: işleyiciye yalnız kimliği ver, metni listeden/DOM'dan oku")
        if said := _page_problems(f"{url}/ui/{name}"):
            found.setdefault(name, []).append("; ".join(said))
    flow = _in_child([page_flow.__file__, url, *names], 240 + 120 * len(names))
    for line in flow if flow is not None else [f"{names[0]}: sayfalar birlikte denenirken tarayıcı yanıt vermedi"] if names else []:
        name, _, said = line.partition(": ")
        found.setdefault(name if name in names else names[0], []).append(said)
    return [f"{name}: {' | '.join(said)[:400]}" for name, said in found.items()] or ["Sayfaların hepsi tarayıcıda hatasız açıldı; bir sayfada kaydedilen veri diğer sayfalarda görünüyor ve silinebiliyor."]
