"""The agents' outputs of a project, put together into one workspace and opened like the assistant's live preview.

Several agents often write the same file (four backend tasks each hand in backend/main.py). Python files with one path
are merged into one by the coder model, as an integration agent would, and the merge is kept only when it compiles;
SQL files are joined; pages with one name are kept side by side and linked from an index page.
"""

from __future__ import annotations

import asyncio
import html
import json
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException

import ai_team
import api_paths
import build_clock
import db
import decompose
import project_integrate
import project_langs
import project_live
import project_run
import project_tests
import service_run
from prompt_loader import load_prompt

router = APIRouter(tags=["output"])
_CODE_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)


def _safe(path: str) -> str:
    parts = [p for p in PurePosixPath(str(path).replace("\\", "/")).parts if p not in ("", ".", "..", "/")]
    return "/".join(parts) or "output.txt"


def collected(project_id: int) -> dict[str, list[tuple[str, str]]]:
    """path -> [(task key, content)] of every finished task's files."""
    found: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for task in db.list_tasks(project_id):
        if task["status"] != "done" or not task.get("files"):
            continue
        try:
            files = json.loads(task["files"])
        except (json.JSONDecodeError, TypeError):
            continue
        for item in files:
            found[_safe(item.get("path", ""))].append((task["key"], str(item.get("content", ""))))
    return {path: _latest_fixes(versions) for path, versions in found.items()}


def _latest_fixes(versions: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """A review's fix task rewrites the file it fixes, so T4-review-fix2 replaces T4 (and an earlier fix of T4) instead of
    being a second, conflicting version of it; the last one written for the same original task stays."""
    last: dict[str, tuple[str, str]] = {}
    for key, text in versions:
        last[key.split("-review-fix")[0]] = (key, text)
    return list(last.values())


async def _merged_python(path: str, versions: list[tuple[str, str]]) -> tuple[str, bool]:
    import workspace_builder as wb

    model = await wb.pick_coder_model(None)
    parts = "\n\n".join(f"# --- {key} ---\n{text}" for key, text in versions)
    answer = await wb._ollama_generate(model, load_prompt("project_merge.txt"), f"Dosya: {path}\n\n{parts}", num_predict=8000, temperature=0.1)
    blocks = _CODE_RE.findall(answer)
    code = max(blocks, key=len) if blocks else ""
    try:
        compile(code, path, "exec")
    except SyntaxError:
        return versions[-1][1], False
    return code, bool(code.strip())


def _undefined(tree) -> set[str]:
    import ast
    import builtins

    known = set(dir(builtins))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            known.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            known |= {(a.asname or a.name).split(".")[0] for a in node.names}
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            known.add(node.id)
        elif isinstance(node, ast.arg):
            known.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            known.add(node.name)
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)} - known


def _restore_missing(code: str, versions: list[tuple[str, str]]) -> str:
    """A merge that drops definitions (the Pydantic models one agent wrote, used by the other's routes) leaves code that
    stops at start with NameError. Each name used but defined nowhere is taken back from the agent's version that defines
    it, with that version's import lines it needs, and put after the imports."""
    import ast

    for _ in range(4):
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return code
        missing = _undefined(tree)
        if not missing:
            return code
        adds, imports = [], []
        for _key, text in versions:
            try:
                other = ast.parse(text)
            except SyntaxError:
                continue
            for node in other.body:
                name = getattr(node, "name", None) or (node.targets[0].id if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) else None)
                if name in missing:
                    adds.append(ast.get_source_segment(text, node) or "")
                    missing.discard(name)
                    imports += [ast.get_source_segment(text, n) or "" for n in other.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        if not adds:
            return code
        lines = code.splitlines(keepends=True)
        after = max((n.end_lineno for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))), default=0)
        new_imports = [line + "\n" for line in dict.fromkeys(imports) if line and line not in code]
        block = "".join(new_imports) + "\n\n" + "\n\n\n".join(adds) + "\n\n\n"
        code = "".join(lines[:after]) + block + "".join(lines[after:])
    return code


def _side_by_side(path: str, versions: list[tuple[str, str]]) -> dict[str, str]:
    pure = PurePosixPath(path)
    return {path: versions[0][1], **{str(pure.with_name(f"{pure.stem}-{key}{pure.suffix}")): text for key, text in versions[1:]}}


def _index(pages: list[str], name: str) -> str:
    links = "".join(f'<li><a href="{html.escape(p)}">{html.escape(p)}</a></li>' for p in pages)
    return (f'<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(name)}</title>'
            f'<style>body{{font-family:system-ui,sans-serif;max-width:720px;margin:40px auto;padding:0 16px}}a{{color:#0b7a75}}</style></head>'
            f"<body><h1>{html.escape(name)}</h1><p>Ajanların yazdığı sayfalar:</p><ul>{links}</ul></body></html>\n")


async def assemble(project_id: int) -> tuple[dict[str, str], list[str]]:
    """(files, notes) of the whole project."""
    files: dict[str, str] = {}
    notes: list[str] = []
    resolved: dict[str, str] = {}
    for path, versions in collected(project_id).items():
        if len(versions) == 1:
            files[path] = versions[0][1]
        elif path.endswith(".py"):
            files[path], merged = await _merged_python(path, versions)
            files[path] = _restore_missing(files[path], versions)
            notes.append(f"{path}: {len(versions)} ajanın sürümü model tarafından birleştirildi." if merged else f"{path}: birleştirme derlenmedi; son sürüm kullanıldı.")
            resolved[path] = "model birleştirdi" if merged else "birleştirme derlenmedi, son sürüm alındı"
        elif path.endswith(".sql"):
            files[path] = "\n\n".join(f"-- {key}\n{text}" for key, text in versions)
            resolved[path] = "şemalar art arda eklendi"
        else:
            files.update(_side_by_side(path, versions))
            notes.append(f"{path}: {len(versions)} ajanın sürümü yan yana kondu.")
            resolved[path] = "sürümler yan yana kondu"
    if resolved:
        _close_conflicts(project_id, resolved)
    return files, notes


def _close_conflicts(project_id: int, resolved: dict[str, str]) -> None:
    """A conflict is closed only by the content the final project now has; how it was resolved is recorded."""
    try:
        open_ones = [c for c in db.list_conflicts(project_id) if not c.get("resolved_at") and c.get("file_path") in resolved]
    except sqlite3.Error:
        return
    for conflict in open_ones:
        db.resolve_conflict(conflict["id"], resolved[conflict["file_path"]])


def _workspace(project: dict[str, Any], files: dict[str, str]) -> Path:
    import workspace_builder as wb

    ws_id = f"proje-{project['id']}"
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    for path, text in files.items():
        (ws_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (ws_dir / path).write_text(text, encoding="utf-8", newline="\n")
    now = datetime.now(UTC).isoformat()
    wb.save_workspace_meta(ws_dir, {"id": ws_id, "name": project["name"], "project_type": "fullstack", "description": f"Proje #{project['id']} ajan çıktıları",
                                    "entry_point": "index.html", "requested_dirs": [], "model": "ajan-ekibi", "prompt": "", "created_at": now, "updated_at": now})
    return ws_dir


JOBS: dict[int, dict[str, Any]] = {}
_BARE_APP = "from fastapi import FastAPI\n\napp = FastAPI()\n"


def _spec(project: dict[str, Any]) -> dict[str, Any]:
    """The specification with its API paths made consistent, also for projects analysed before that was done."""
    raw = project.get("spec")
    try:
        spec = raw if isinstance(raw, dict) else json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    import contract_probe
    import doc_checks

    if contract := contract_probe.parse(str(project.get("document") or "")):
        spec = {**spec, "contract": contract}
    if design := doc_checks.design_text(str(project.get("document") or "")):
        spec = {**spec, "design": design}  # the pages are written to the document's palette, fonts and layout
    if doc_checks.document_endpoints(str(project.get("document") or "")):
        return spec  # the document names its endpoints: they are the contract, nothing is renamed or added
    try:
        found = decompose.RequirementsSpec.model_validate(spec)
    except ValueError:
        return spec
    return {**spec, "api_endpoints": [e.model_dump() for e in api_paths.tidy(found.api_endpoints, found.entities)]}


@dataclass
class _Run:
    """One build: the job the page follows, the workspace, the files, the project and its specification."""

    job: dict[str, Any]
    ws_dir: Path
    files: dict[str, str]
    project: dict[str, Any]
    spec: dict[str, Any]
    language: str = ""  # "" for the FastAPI backend, else the key of the language the service is written in
    pages_done: bool = False  # the pages under ui/ are final: starting the app must not put the agents' drafts back
    platform_written: bool = False  # the backend is the platform's own, written from the specification
    ai_tried: bool = False  # the agents' repair rounds ran at least once, so the platform's own backend may take over
    backend_ok: bool = False  # every endpoint answered in the last check and the backend was not changed since
    seen: list[str] | None = None  # what the browser found in the last page check, while the pages were not rewritten since
    building: bool = False  # a build: the data is only what its checks wrote, so changed code starts on an empty database
    code_seen: str = ""  # the backend code the app was last started with

    async def fixed(self, faults: list[str], gaps: list[dict[str, Any]] | None = None) -> bool:
        self.backend_ok = False
        if self.language:  # that service was already repaired against its tests; only what a program can fix is left
            import service_craft

            return service_craft.tidy(self.ws_dir, "\n".join(faults))
        if any(re.search(r": 5\d\d\b", fault) for fault in faults):  # the app's own error says why, not just that it failed
            said = await asyncio.to_thread(project_run.logs, self.ws_dir.name)
            if errors := [line for line in said.splitlines() if not line.startswith("INFO:")]:
                faults = [*faults, "Uygulamanın hata kaydı (son satırlar):\n" + "\n".join(errors[-25:])]
        if not await project_integrate.complete_backend(self.ws_dir, self.spec, gaps or [], faults):
            return False
        self.files["backend/main.py"] = (self.ws_dir / "backend" / "main.py").read_text(encoding="utf-8")
        return True

    async def started(self, keep_ui: bool = False) -> str:
        """Start the app; when it does not even start (bad import, bad SQL), the crash goes back to the integration agent."""
        for attempt in range(project_integrate.REPAIRS + 1):
            try:
                url = await self._start(keep_ui)
                self.job["preview"] = url  # the page shows the app while the rest is still written and checked
                return url
            except OSError as exc:
                if attempt == project_integrate.REPAIRS:
                    raise
                self.job["stage"] = "Uygulama başlamadı; entegrasyon ajanı hatayı düzeltiyor"
                if not await self.fixed([f"Uygulama başlarken çöktü: {str(exc)[-1800:]}"]):
                    raise
        raise OSError("Uygulama başlatılamadı.")

    async def _start(self, keep_ui: bool) -> str:
        keep_ui = keep_ui or self.pages_done
        code = "".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted((self.ws_dir / "backend").glob("*.py")))
        if self.building and self.code_seen and code != self.code_seen:  # an earlier round's tables (other columns, NOT NULL
            _set_aside(self.ws_dir)  # fields the new code never fills) would refuse every record the new code saves
        self.code_seen = code
        if not self.language:
            return (await project_live.start(self.ws_dir, self.files, self.project["name"], keep_ui=keep_ui))["url"]
        import workspace_builder as wb

        if not keep_ui:
            project_live._ui(self.ws_dir, self.files, self.project["name"])
        return (await asyncio.to_thread(project_run.start, self.ws_dir, wb.load_workspace_meta(self.ws_dir)))["url"]

    async def backend(self) -> str:
        """Start the backend and complete it against the specification; the running address."""
        if self.language:
            said = await project_langs.write_backend(self.ws_dir, self.project.get("document") or "", self.spec, self.language, lambda line: self.job.update(stage=line))
            self.spec = said[1]
            self.job["notes"] = [f"Arka uç {service_run.NAMES[self.language]} ile yazıldı ve kapalı Docker ortamında test edildi: davranış testleri {said[0]}."]
            return await self.started()
        url = await self.started()
        for _round in range(project_integrate.REPAIRS):
            openapi = (await asyncio.to_thread(httpx.get, f"{url}/openapi.json", timeout=15)).json()
            gaps, faults = project_integrate.missing_endpoints(self.spec, openapi), await asyncio.to_thread(project_integrate.called, url, self.spec)
            if not gaps and not faults:
                self.backend_ok = True
                break
            if gaps and not self.named_api() and ((self.ai_tried and len(gaps) * 2 >= len(self.spec.get("api_endpoints", []))) or not build_clock.allows(600)):  # the model had its try and most of the API is still missing: the platform writes it
                self.job["stage"] = "Arka uç şartnameden platform tarafından yazılıyor"
                url = await self.platform_backend()
                continue
            if not build_clock.allows(600):
                self.job["notes"] = [*self.job.get("notes", []), "Süre sınırı (20 dk): arka ucun kalan onarımları yapılmadı; \"Düzelt\" alanından isteyebilirsin."]
                break
            self.job["stage"] = f"Entegrasyon ajanı arka ucu tamamlıyor ({len(gaps)} eksik uç, {len(faults)} hata)"
            self.ai_tried = True
            if not await self.fixed(faults, gaps):  # the model gave nothing usable in its time: the platform's backend, if the API is largely missing
                if gaps and len(gaps) * 2 >= len(self.spec.get("api_endpoints", [])) and not self.named_api():
                    url = await self.platform_backend()
                break
            url = await self.started()
        if not self.backend_ok and not self.platform_written and self.ai_tried and not self.named_api():  # the specification's own fields are still refused or lost: the platform's backend takes exactly them
            faults = await asyncio.to_thread(project_integrate.called, url, self.spec)
            if any("şartnamedeki alan" in f or "saklanmıyor" in f or re.search(r": 5\d\d", f) for f in faults):
                url = await self.platform_backend()
        return url

    def named_api(self) -> bool:
        """The document names its own endpoints (search, recent, ...): the platform's generic CRUD backend cannot stand in
        for them, so the agents' backend is kept and what still fails is reported instead of replaced."""
        import doc_checks

        return bool(doc_checks.document_endpoints(str(self.project.get("document") or "")))

    async def platform_backend(self) -> str:
        """The backend written from the specification by the platform itself (crud_backend); the app started with it."""
        import crud_backend

        (self.ws_dir / "backend" / "main.py").write_text(crud_backend.source(self.spec), encoding="utf-8", newline="\n")
        self.files["backend/main.py"] = (self.ws_dir / "backend" / "main.py").read_text(encoding="utf-8")
        self.backend_ok = False
        self.platform_written = True
        self.job["notes"] = [*self.job.get("notes", []), "Arka uç ajanların kodundan tamamlanamadı; platform şartnameden kendi arka ucunu yazdı."]
        return await self.started()

    def fallback(self, failed: dict[str, str]) -> None:
        """A page that still fails is replaced by the page the platform builds from the specification (form, list, edit, delete);
        a page whose only fault is how it looks on a phone stays."""
        import crud_page

        pages = self.spec.get("pages", [])
        menu = " ".join(f'<a href="/ui/{project_integrate.page_file(p["name"])}">{html.escape(p["name"])}</a>' for p in pages)
        for page in pages:
            file = project_integrate.page_file(page["name"])
            if file in failed and not re.fullmatch(r"360 piksel[^|]*", failed[file].strip()):
                (self.ws_dir / "ui" / file).write_text(crud_page.page(self.spec, page["name"], page.get("entities") or [], menu), encoding="utf-8", newline="\n")
                self.job["notes"] = [*self.job.get("notes", []), f"{file}: ajanın sayfası denemelerde başarısız oldu; platform şartnameden kendi sayfasını yazdı."]

    async def pages_checked(self, url: str, drafts: dict[str, str]) -> str:
        """Pages that fail in the browser are written again with what failed, at most twice."""
        for _round in range(2):
            if not build_clock.allows(200 if _round == 0 else 420):  # no time to try the pages: the platform's own pages replace the unchecked ones
                if _round == 0:
                    self.job["stage"] = "Süre sınırı: sayfalar platformun kendi sayfasıyla yazılıyor"
                    self.fallback({project_integrate.page_file(p["name"]): "süre" for p in self.spec.get("pages", [])})
                    self.seen = []
                    url = await self.started(keep_ui=True)
                break
            self.job["stage"] = "Sayfalar tarayıcıda deneniyor"
            found = await asyncio.to_thread(project_integrate.page_faults, url, self.ws_dir, self.spec.get("api_endpoints", []))
            failed = project_integrate.failing_pages(found)
            self.seen = found
            if not failed:
                break
            if empty := [f"{page}: {said}" for page, said in failed.items() if "alanlar boş geliyor" in said]:  # the backend may drop the fields
                self.job["stage"] = "Formun alanları arka uçta saklanmıyor; entegrasyon ajanı arka ucu düzeltiyor"
                await self.fixed([f"{line}\nFormun gönderdiği alanlar: {project_integrate.form_fields(self.ws_dir / 'ui' / line.split(':', 1)[0])}. "
                                  "Arka uç bu alanların hepsini kabul edip saklamalı ve listede aynı adlarla döndürmeli." for line in empty])
            self.job["stage"] = "Hatalı sayfalar platformun kendi sayfasıyla değiştiriliyor"
            self.fallback(failed)
            self.seen = None
            url = await self.started(keep_ui=True)
        return url

    async def clean(self) -> str:
        """The trial records go; an app that fills an empty database by itself is told to stop."""
        for _round in range(2):
            self.job["stage"] = "Deneme kayıtları siliniyor"
            await asyncio.to_thread(project_run.forget_data, self.ws_dir.name)
            for stored in (self.ws_dir / ".data").glob("*"):  # every database file there was written by the checks, whatever the app named it
                if stored.suffix in (".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".db-journal") and stored.is_file():
                    stored.unlink(missing_ok=True)
            url = await self.started(keep_ui=True)
            made_up = await asyncio.to_thread(project_integrate.seeded, url, self.spec)
            if not made_up:
                return url
            self.job["stage"] = "Kod kendiliğinden örnek kayıt ekliyor; entegrasyon ajanı kaldırıyor"
            if not await self.fixed(made_up):
                break
        raise OSError("Uygulama boş veritabanında kendiliğinden kayıt ekliyor ve bu düzeltilemedi.")


async def _build(project_id: int) -> None:
    job = JOBS[project_id]
    project = db.get_project(project_id) or {}
    spec = _spec(project)
    job["ends_at"] = build_clock.start(build_clock.budget_for(spec))
    job["team"] = ai_team.roster(("backend", "frontend"))
    job["stage"] = "Ajanların çıktıları birleştiriliyor"
    files, notes = await assemble(project_id)
    if spec.get("api_endpoints") and not project_live.has_backend(files):
        files["backend/main.py"] = _BARE_APP  # the agents wrote no backend; the integration agent writes it from the specification
    if not any(p.endswith(".html") for p in files) and not spec.get("pages"):
        raise ValueError("Henüz web sayfası üreten tamamlanmış görev yok.")
    files.setdefault("index.html", _index(sorted(p for p in files if p.endswith(".html")), project["name"]))
    ws_dir = _workspace(project, files)
    if not project_live.has_backend(files):
        job.update(url=f"/api/studio/workspaces/{ws_dir.name}/preview/index.html", notes=notes)
        return
    asked = _asked(project, ws_dir)
    run = _Run(job, ws_dir, files, project, spec, asked["language"], building=True)
    job["stage"] = "Arka uç kutuda başlatılıyor"
    url = await run.backend()
    spec = run.spec
    notes += job.get("notes", [])
    if spec.get("pages"):
        drafts = {p: files[p] for p in files if p.endswith(".html") and p != "index.html"}
        fallen: list[str] = []
        written = await project_integrate.write_pages(ws_dir, spec, drafts, lambda line: job.update(stage=line), fallen=fallen)
        if fallen:
            notes.append(f"Süre ya da model yetmediği için şu sayfaları platform şartnameden şablonla yazdı (yapay zeka yazmadı): {', '.join(fallen)}.")
        if written:
            for stale in (ws_dir / "ui").glob("*.html"):  # an agent's own pages that the specification does not ask for
                if stale.name != "index.html" and stale.name not in written:
                    stale.unlink()
            (ws_dir / "ui" / "index.html").write_text(_index([f"/ui/{name}" for name in written], project["name"]), encoding="utf-8", newline="\n")
        job["stage"] = "Uygulama son haliyle başlatılıyor"
        url = await run.pages_checked(await run.started(keep_ui=True), drafts)
    said, url = await _agent_tests(run, project_id, url)
    notes += said
    job["stage"] = "Uç noktalar ve sayfalar deneniyor"
    faults = [] if run.backend_ok else await asyncio.to_thread(project_integrate.called, url, spec)
    notes.append("Şartnamedeki uç noktaların hepsi yanıt veriyor." if not faults else "Hâlâ sorunlu uç noktalar: " + "; ".join(faults[:8]))
    seen = await _seen(run, url, ws_dir)
    url = await run.clean()
    notes += await asyncio.to_thread(_delivery, ws_dir, asked)
    job.update(url=url, running=True, notes=[*notes, *seen, "Denemede eklenen kayıtlar silindi; uygulama boş veritabanıyla açıldı."])
    _remember(ws_dir, asked["language"], job["notes"])


async def _agent_tests(run: _Run, project_id: int, url: str) -> tuple[list[str], str]:
    """The agents' own tests run in the sandbox; failures go back to the integration agent while there is time (two runs
    at most). (notes, the address of the app after any repair)."""
    fixed_url: list[str] = []

    async def repair(faults: list[str]) -> bool:
        if run.platform_written or not build_clock.allows(400) or not await run.fixed(faults):
            return False
        fixed_url.append(await run.started(keep_ui=True))
        return True

    notes = await project_tests.checked(project_id, run.ws_dir, repair, lambda line: run.job.update(stage=line))
    return notes, fixed_url[-1] if fixed_url else url


async def _seen(run: _Run, url: str, ws_dir: Path) -> list[str]:
    """What the pages did in the browser: the check the build already made, else a fresh one. Pages the platform wrote itself
    after the last check are left unchecked when little time is left (the whole check takes minutes); the note says so."""
    if run.seen is not None:
        return run.seen
    if not build_clock.allows(300):
        return ["Sayfalar platformun kendi sayfasıyla yazıldı; süre sınırı (20 dk) yüzünden son tarayıcı denemesi yapılmadı."]
    return await asyncio.to_thread(project_integrate.page_faults, url, ws_dir, run.spec.get("api_endpoints", []))


def _remember(ws_dir: Path, language: str, notes: list[str]) -> None:
    """A finished build is kept with its workspace, so opening the project again starts it in seconds instead of building it again."""
    import workspace_builder as wb

    meta = wb.load_workspace_meta(ws_dir)
    meta["built"] = {"language": language, "notes": notes, "at": datetime.now(UTC).isoformat()}
    wb.save_workspace_meta(ws_dir, meta)


async def _reopen(project_id: int) -> None:
    """Start the app built earlier, as it was left."""
    import workspace_builder as wb

    job = JOBS[project_id]
    ws_dir = wb.safe_workspace_dir(f"proje-{project_id}")
    meta = wb.load_workspace_meta(ws_dir)
    built = meta.get("built") or {"language": (meta.get("service") or {}).get("language", ""), "notes": []}  # built before builds were kept
    run = _Run(job, ws_dir, {}, db.get_project(project_id) or {}, {}, built.get("language", ""))
    url = await run._start(keep_ui=True)
    job.update(url=url, running=True, notes=[f"Daha önce oluşturulan uygulama açıldı ({built.get('at', '')[:16].replace('T', ' ')}); baştan oluşturmak için \"Yeniden oluştur\".", *built.get("notes", [])])


async def _revise(project_id: int, wish: str, part: str) -> None:
    """The user's correction applied to the built app by the team member of that part, then checked like a build."""
    import workspace_builder as wb

    job = JOBS[project_id]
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
    run = _Run(job, ws_dir, {}, project, _spec(project), built.get("language", ""), pages_done=True)
    if part != "pages":
        url = await _changed_backend(run, ws_dir, line, job)
    else:
        url = await run.started()
    if part != "backend" and run.spec.get("pages"):
        drafts = {f"ui/{p.name}": p.read_text(encoding="utf-8") for p in sorted((ws_dir / "ui").glob("*.html")) if p.name != "index.html"}
        wanted = {project_integrate.page_file(p["name"]): wish for p in run.spec["pages"]}
        await project_integrate.write_pages(ws_dir, run.spec, drafts, lambda said: job.update(stage=f"Arayüz geliştirici ({ai_team.model('frontend')}): {said}"), wanted)
        url = await run.pages_checked(await run.started(), drafts)
    job["stage"] = "Uç noktalar ve sayfalar deneniyor"
    faults = await asyncio.to_thread(project_integrate.called, url, run.spec)
    seen = await _seen(run, url, ws_dir)
    url = await run.clean()
    notes = [f"Model kodu değiştirdi (isteğin tamamının uygulandığı otomatik doğrulanmaz; uygulamada deneyin): {wish[:300]}", "Şartnamedeki uç noktaların hepsi yanıt veriyor." if not faults else "Hâlâ sorunlu uç noktalar: " + "; ".join(faults[:8]),
             *job.get("notes", []), *seen]
    job.update(url=url, running=True, notes=notes)
    _remember(ws_dir, run.language, notes)


async def _changed_backend(run: _Run, ws_dir: Path, line: str, job: dict[str, Any]) -> str:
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

    job = JOBS[project_id]
    project_integrate.REQUESTED.set(True)
    ws_dir = wb.safe_workspace_dir(f"proje-{project_id}")
    meta = wb.load_workspace_meta(ws_dir)
    built = meta.get("built") or {"language": (meta.get("service") or {}).get("language", "")}
    project = {**(db.get_project(project_id) or {})}
    run = _Run(job, ws_dir, {}, project, _spec(project), built.get("language", ""), pages_done=True)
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
    _remember(ws_dir, run.language, job["notes"])


@router.post("/api/projects/{project_id}/conform")
async def conform(project_id: int) -> dict[str, Any]:
    """Bring the built app to the document's API contract, function by function (a long job: poll /web)."""
    if not db.get_project(project_id):
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    known = JOBS.get(project_id)
    if known and not known.get("done"):
        raise HTTPException(status_code=409, detail="Uygulama şu an hazırlanıyor; bitince tekrar dene.")
    if not _built_before(project_id):
        raise HTTPException(status_code=409, detail="Önce uygulama oluşturulmalı.")
    JOBS[project_id] = {"stage": "Sözleşme denetimi başladı", "done": False, "notes": []}
    asyncio.get_running_loop().create_task(_guarded(project_id, _conform))
    return JOBS[project_id]


def _built_before(project_id: int) -> bool:
    import workspace_builder as wb

    ws_dir = wb.safe_workspace_dir(f"proje-{project_id}")
    meta = wb.load_workspace_meta(ws_dir)
    if meta.get("built"):
        return True
    pages = [p for p in (ws_dir / "ui").glob("*.html") if p.name != "index.html"] if (ws_dir / "ui").is_dir() else []
    backend = (ws_dir / "server.py").is_file() or bool(meta.get("service"))
    return bool(pages) and backend and "proje-" in ws_dir.name


def _asked(project: dict[str, Any], ws_dir: Path) -> dict[str, Any]:
    """What the requirements ask for besides the app; an app that uses Ollama gets the computer's Ollama through the run gate."""
    import config
    import workspace_builder as wb

    asked = project_langs.wants(project.get("document") or "")
    meta = wb.load_workspace_meta(ws_dir)
    meta.update(ollama=config.MASTER_MODEL if asked["ollama"] else "", document=str(project.get("document") or "")[:40000], database="" if asked["language"] else asked["database"])
    wb.save_workspace_meta(ws_dir, meta)
    return asked


def _delivery(ws_dir: Path, asked: dict[str, Any]) -> list[str]:
    """Dockerfile, docker-compose and the GitHub Actions workflow when the requirements ask for them; the files are in the project."""
    if not (asked["docker"] or asked["github"]):
        return []
    import ci_flow
    import workspace_builder as wb

    try:
        ci_flow.write(ws_dir, wb.load_workspace_meta(ws_dir))
    except ValueError as exc:
        return [f"Docker/GitHub dosyaları yazılamadı: {exc}"]
    return ["Dockerfile, docker-compose.yml ve .github/workflows/ci.yml yazıldı; projeyi GitHub'a göndermek için uygulama panelindeki \"GitHub'a gönder\" düğmesini kullan."]


async def _guarded(project_id: int, work: Any = _build) -> None:
    try:
        await work(project_id)
    except (OSError, ValueError, httpx.HTTPError, RuntimeError) as exc:
        said = str(exc)
        JOBS[project_id]["error"] = said if len(said) <= 1200 else f"{said[:300]}\n...\n{said[-900:]}"  # a traceback's cause is at its end
    finally:
        JOBS[project_id]["done"] = True


@router.post("/api/projects/{project_id}/web", status_code=202)
async def open_in_web(project_id: int, rebuild: bool = False) -> dict[str, Any]:
    """Starts the build; a build that is running, or one that finished well, is returned as it is unless a rebuild is asked for."""
    if not db.get_project(project_id):
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    known = JOBS.get(project_id)
    if known and (not known.get("done") or (not rebuild and known.get("url") and not known.get("error"))):
        return known
    again = not rebuild and not known and _built_before(project_id)
    if not again:
        _set_aside_old_data(project_id)
    JOBS[project_id] = {"stage": "Daha önce oluşturulan uygulama başlatılıyor" if again else "Başlıyor", "done": False, "notes": []}
    asyncio.get_running_loop().create_task(_guarded(project_id, _reopen if again else _build))
    return JOBS[project_id]


def _set_aside_old_data(project_id: int) -> None:
    """A new build writes new code: a database left by the earlier build keeps its old tables (CREATE TABLE IF NOT EXISTS
    does not change them) and the new code fails on them. The old files are moved to .data/onceki/<time>/, not deleted."""
    import workspace_builder as wb

    _set_aside(wb.safe_workspace_dir(f"proje-{project_id}"))


def _set_aside(ws_dir: Path) -> None:
    data = ws_dir / ".data"
    old = [p for p in data.glob("*") if p.is_file() and p.suffix in (".db", ".sqlite", ".sqlite3")] if data.is_dir() else []
    if old:
        keep = data / "onceki" / datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        keep.mkdir(parents=True, exist_ok=True)
        for path in old:
            path.rename(keep / path.name)


_PARTS = {"pages", "backend", "both"}


@router.post("/api/projects/{project_id}/revise", status_code=202)
async def revise(project_id: int, body: dict[str, str]) -> dict[str, Any]:
    """"Şuraları düzelt": the request goes to the team member of that part; the app is checked again and reopened."""
    wish, part = str(body.get("text") or "").strip()[:2000], str(body.get("part") or "both")
    if not wish or part not in _PARTS:
        raise HTTPException(status_code=400, detail="Ne değişmesi gerektiğini yaz ve sayfalar, arka uç ya da ikisi seçeneklerinden birini seç.")
    if not db.get_project(project_id):
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    known = JOBS.get(project_id)
    if known and not known.get("done"):
        raise HTTPException(status_code=409, detail="Uygulama şu an hazırlanıyor; bitince tekrar dene.")
    if not _built_before(project_id):
        raise HTTPException(status_code=409, detail="Önce uygulama oluşturulmalı.")
    JOBS[project_id] = {"stage": "Düzeltme isteği alındı", "done": False, "notes": []}
    asyncio.get_running_loop().create_task(_guarded(project_id, lambda pid: _revise(pid, wish, part)))
    return JOBS[project_id]


@router.post("/api/projects/{project_id}/github")
async def to_github(project_id: int, body: dict[str, str] | None = None) -> dict[str, str]:
    """Commit the built project and push it: to the address given, or to a new private repository opened with the user's gh sign-in."""
    import github_flow
    import workspace_builder as wb

    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    ws_dir = wb.safe_workspace_dir(f"proje-{project_id}")
    if not (ws_dir / "ui").is_dir():
        raise HTTPException(status_code=409, detail="Önce uygulama oluşturulmalı.")
    ignore = ws_dir / ".gitignore"
    if not ignore.is_file():
        ignore.write_text(".deps/\n.data/\ndata/\n__pycache__/\nserver.py\n.env\n", encoding="utf-8")
    given = body or {}
    said = await asyncio.to_thread(github_flow.publish, ws_dir, project["name"], "Proje: uygulama", url=given.get("url", ""), create=given.get("create", "private"))
    return {"message": said}


@router.get("/api/projects/{project_id}/web")
def web_status(project_id: int) -> dict[str, Any]:
    if project_id not in JOBS:
        raise HTTPException(status_code=404, detail="Bu proje için web derlemesi başlatılmadı.")
    return JOBS[project_id]
