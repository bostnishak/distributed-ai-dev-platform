"""A built app changed after the build: the user's correction (Düzelt) and the document-contract rounds (conform).

Moved out of project_web, which these functions use (`pw`); project_web imports this module only inside its endpoints."""
from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import ai_team
import build_clock
import db
import project_integrate
import project_web as pw


async def _revise(project_id: int, wish: str, part: str) -> None:
    """The user's correction applied to the built app by the team member of that part, then checked like a build."""
    import workspace_builder as wb

    job = pw.JOBS[project_id]
    job["ends_at"] = build_clock.start()
    project_integrate.REQUESTED.set(True)
    ws_dir = wb.safe_workspace_dir(f"proje-{project_id}")
    meta = wb.load_workspace_meta(ws_dir)
    built = meta.get("built") or {"language": (meta.get("service") or {}).get("language", "")}
    line = f"Kullanıcının düzeltme isteği: {wish}"
    project = {**(db.get_project(project_id) or {})}
    project["document"] = f"{project.get('document') or ''}\n\n{line}"
    meta.update(document=project["document"][-40000:], revisions=[*meta.get("revisions", []), {"wish": wish, "part": part, "at": datetime.now(UTC).isoformat()}])
    wb.save_workspace_meta(ws_dir, meta)
    run = pw._Run(job, ws_dir, {}, project, pw._spec(project), built.get("language", ""), pages_done=True)
    if part != "pages":
        url = await _changed_backend(run, ws_dir, line, job)
    else:
        url = await run.started()
    if part != "backend" and run.spec.get("pages"):
        url = await _changed_pages(run, ws_dir, wish, job)
    job["stage"] = "Uç noktalar ve sayfalar deneniyor"
    faults = await asyncio.to_thread(project_integrate.called, url, run.spec)
    seen = await pw._seen(run, url, ws_dir)
    url = await run.clean()
    notes = [f"Model kodu değiştirdi (isteğin tamamının uygulandığı otomatik doğrulanmaz; uygulamada deneyin): {wish[:300]}", "Şartnamedeki uç noktaların hepsi yanıt veriyor." if not faults else "Hâlâ sorunlu uç noktalar: " + "; ".join(faults[:8]),
             *job.get("notes", []), *seen]
    job.update(url=url, running=True, notes=notes)
    pw._remember(ws_dir, run.language, notes)


_LEFT_ALONE = r"(?:\.html?)?['\u2019]?\w*(?:\s+(?:sayfa\w*|da|de|ise|aynen))*\s+(?:dokunma\w*|değiştirme\w*|aynı kalsın|unchanged|alone)\b"


def _named_pages(wish: str, pages: list[dict[str, Any]]) -> list[str]:
    """The page files a requested change is for: the ones it names (file first, else the page's name), never one it says to
    leave alone; every page when it names none. Empty when it names only files the specification does not have."""
    files = {project_integrate.page_file(p["name"]): re.sub(r"\([^)]*\)", "", p["name"]).strip() for p in pages}
    by_file, by_name, kept = [], [], set()
    for file, name in files.items():
        stem = re.escape(file.removesuffix(".html"))
        called = [rf"(?<![\w/.=-]){stem}(?![\w-])"] if "_" in stem else []
        if name:
            words = r"\s+(?:(?:a|an|the)\s+)?".join(map(re.escape, name.split()))  # "Add Book" is also "Add a Book"
            called.append(rf"(?<!\w){words}(?!\w)" + ("" if " " in name else r"(?=\s+(?:sayfa|page))"))
        spellings = [rf"(?<![\w-]){stem}\.html?\b", *called]
        if any(re.search(f"(?:{one}){_LEFT_ALONE}|(?:do not|don't) (?:change|touch) (?:the )?(?:{one})", wish, re.IGNORECASE) for one in spellings):
            kept.add(file)
        elif re.search(spellings[0], wish, re.IGNORECASE):
            by_file.append(file)
        elif any(re.search(one, wish, re.IGNORECASE) for one in called):
            by_name.append(file)
    if named := by_file or by_name:
        return named
    if not kept and re.search(r"[\w-]+\.html?\b", wish):
        return []
    return [file for file in files if file not in kept]


async def _changed_pages(run: pw._Run, ws_dir: Path, wish: str, job: dict[str, Any]) -> str:
    """The requested change applied to the pages it is for. Every other page is left byte for byte as it was, also when the
    browser check would have replaced it."""
    ui = ws_dir / "ui"
    targets = _named_pages(wish, run.spec["pages"])
    if not targets:
        job["notes"] = [*job.get("notes", []), "İstekte adı geçen sayfa uygulamada yok; hiçbir sayfa değiştirilmedi."]
        return await run.started()
    url = await run.started()
    drafts = {f"ui/{p.name}": p.read_text(encoding="utf-8") for p in sorted(ui.glob("*.html")) if p.name != "index.html"}
    partial = len(targets) < len(run.spec["pages"])
    others = {p: p.read_bytes() for p in ui.glob("*.html") if p.name not in targets} if partial else {}
    try:
        await project_integrate.write_pages(ws_dir, run.spec, drafts, lambda said: job.update(stage=f"Arayüz geliştirici ({ai_team.model('frontend')}): {said}"),
                                            dict.fromkeys(targets, wish))
        url = await run.pages_checked(await run.started(), drafts)
    finally:
        for page, before in others.items():
            if page.read_bytes() != before:
                page.write_bytes(before)
                run.seen = None  # what the check saw was not this page
                job["notes"] = [n for n in job.get("notes", []) if not n.startswith(f"{page.name}: ")]
    return url


async def _changed_backend(run: pw._Run, ws_dir: Path, line: str, job: dict[str, Any]) -> str:
    """The requested change applied by the backend developer. A change that leaves more endpoints failing than before
    (a small model rewrites the whole file and breaks what worked) is undone: the app keeps the code that worked better."""
    main = ws_dir / "backend" / "main.py"
    before = main.read_text(encoding="utf-8") if main.is_file() else ""
    job["stage"] = "Uygulamanın şimdiki hali deneniyor"
    faults_before = await asyncio.to_thread(project_integrate.called, await run.started(), run.spec) if before else []
    job["stage"] = f"Arka uç geliştirici ({project_integrate._repair_model()}) isteği uyguluyor"  # the model the change really goes to
    if not run.language and not await run.fixed([line]):
        raise ValueError("Model arka ucu değiştiremedi.")
    url = await run.backend()
    faults_after = await asyncio.to_thread(project_integrate.called, url, run.spec)
    if before and len(faults_after) > len(faults_before):
        main.write_text(before, encoding="utf-8", newline="\n")
        job["notes"] = [*job.get("notes", []), f"İstek uygulanınca çalışan uç noktalar bozuldu ({'; '.join(faults_after[:3])}); "
                        "değişiklik geri alındı, önceki kod duruyor. İsteği daha küçük parçalara bölüp tekrar deneyebilirsin."]
        url = await run.started()
    return url


def _route_functions(code: str) -> list[tuple[str, re.Pattern[str], str]]:
    """(method, path pattern, function name) of every @app.get/post/... route in the backend."""
    import ast

    out = []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return out
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.args and isinstance(dec.args[0], ast.Constant):
                    path = str(dec.args[0].value)
                    out.append((dec.func.attr.upper(), re.compile("^" + re.sub(r"\\\{[^}]+\\\}|\{[^}]+\}", "[^/]+", re.escape(path).replace("\\{", "{").replace("\\}", "}")) + "$"), node.name))
    return out


def _fault_function(fault: str, routes: list[tuple[str, re.Pattern[str], str]]) -> str:
    m = re.match(r"(GET|POST|PUT|PATCH|DELETE) (/[^\s:?]*)", fault)
    if not m:
        return ""
    return next((name for method, pattern, name in routes if method == m[1] and pattern.match(m[2].replace("{id}", "1"))), "")


async def _conform(project_id: int, rounds: int = 8) -> None:
    """The built app brought to the document's contract one function at a time: each round the endpoint faults (the document's
    status codes, response keys and messages included) are grouped by the function that serves them, and the model is asked
    to change that function only. A round that leaves more faults than before is undone; the loop ends when none are left,
    or after `rounds` rounds without progress."""
    import workspace_builder as wb

    job = pw.JOBS[project_id]
    project_integrate.REQUESTED.set(True)
    ws_dir = wb.safe_workspace_dir(f"proje-{project_id}")
    meta = wb.load_workspace_meta(ws_dir)
    built = meta.get("built") or {"language": (meta.get("service") or {}).get("language", "")}
    project = {**(db.get_project(project_id) or {})}
    run = pw._Run(job, ws_dir, {}, project, pw._spec(project), built.get("language", ""), pages_done=True)
    main = ws_dir / "backend" / "main.py"
    url = await run.started()
    faults = await asyncio.to_thread(project_integrate.called, url, run.spec, True)
    stuck: set[str] = set()
    tried = 0
    while faults and tried < rounds:
        routes = _route_functions(main.read_text(encoding="utf-8"))
        grouped: dict[str, list[str]] = {}
        for fault in faults:
            name = _fault_function(fault, routes)
            if name and name not in stuck:
                grouped.setdefault(name, []).append(fault)
        if not grouped:
            break
        name, lines = next(iter(grouped.items()))
        tried += 1
        job["started"] = job["ends_at"] = build_clock.start()
        job["stage"] = f"Sözleşmeye uyduruluyor ({tried}/{rounds}): {name} ({len(faults)} fark kaldı)"
        before = main.read_text(encoding="utf-8")
        wish = (f"Değiştirilecek fonksiyon: {name} (gerekirse ona bağlı model sınıfları da). Başka fonksiyona dokunma. "
                "Belgedeki sözleşmeden şu farklar var:\n" + "\n".join(lines[:6]))
        if not await run.fixed([wish]):
            stuck.add(name)
            continue
        try:
            url = await run.started()
            now = await asyncio.to_thread(project_integrate.called, url, run.spec, True)
        except OSError:
            now = [*faults, *faults]
        if len(now) < len(faults):
            faults = now
            job["notes"] = [*job.get("notes", []), f"{name}: sözleşmeye yaklaştı ({len(lines)} farktan sonra {len(now)} kaldı)."]
        else:
            main.write_text(before, encoding="utf-8", newline="\n")
            stuck.add(name)
            url = await run.started()
            job["notes"] = [*job.get("notes", []), f"{name}: değişiklik farkı azaltmadı, geri alındı."]
    url = await run.clean()
    job.update(url=url, running=True, notes=[*job.get("notes", []), "Sözleşme farkı kalmadı." if not faults else f"Belge sözleşmesinden {len(faults)} fark kaldı: " + "; ".join(faults[:6])])
    pw._remember(ws_dir, run.language, job["notes"])
