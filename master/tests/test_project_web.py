"""Opening a project's agent outputs in the web preview."""

import asyncio
import json

import pytest

import db
import project_revise
import project_web

pytestmark = pytest.mark.integration


def test_outputs_are_put_together(monkeypatch):
    tasks = [
        {"key": "T7", "status": "done", "files": json.dumps([{"path": "frontend/index.html", "content": "<p>a</p>"}])},
        {"key": "T8", "status": "done", "files": json.dumps([{"path": "frontend/index.html", "content": "<p>b</p>"}])},
        {"key": "T2", "status": "done", "files": json.dumps([{"path": "../db/schema.sql", "content": "CREATE TABLE a(x);"}])},
        {"key": "T3", "status": "failed", "files": json.dumps([{"path": "x.py", "content": "y"}])},
    ]
    monkeypatch.setattr(db, "list_tasks", lambda project_id: tasks)
    files, notes = asyncio.run(project_web.assemble(1))
    assert files == {"frontend/index.html": "<p>a</p>", "frontend/index-T8.html": "<p>b</p>", "db/schema.sql": "CREATE TABLE a(x);"}
    assert notes and "yan yana" in notes[0]


def test_a_merge_that_does_not_compile_keeps_the_last_version(monkeypatch):
    import workspace_builder as wb

    async def model(preferred=None):
        return "m"

    async def answer(*args, **kwargs):
        return "```python\ndef broken(:\n```"

    monkeypatch.setattr(wb, "pick_coder_model", model)
    monkeypatch.setattr(wb, "_ollama_generate", answer)
    assert asyncio.run(project_web._merged_python("a.py", [("T3", "a = 1\n"), ("T4", "b = 2\n")])) == ("b = 2\n", False)


def test_every_page_keeps_its_own_address_when_served():
    import project_live

    served = project_live.ui_files({"frontend/index.html": "<a href='http://localhost:8000/api/x'>a</a>", "frontend/index-T8.html": "b",
                                    "frontend/app.js": "fetch('http://127.0.0.1:8000/api/x')", "backend/main.py": "x"}, "Ad")
    assert served["frontend-index.html"] == "<a href='/api/x'>a</a>" and served["index-T8.html"] == "b" and served["app.js"] == "fetch('/api/x')"
    assert "/ui/frontend-index.html" in served["index.html"] and "main.py" not in served


def test_the_specification_says_which_endpoints_are_missing():
    import project_integrate

    spec = {"api_endpoints": [{"method": "GET", "path": "/api/kitaplar"}, {"method": "PUT", "path": "/api/kitaplar/{id}"}, {"method": "POST", "path": "/api/uyeler/giris"}]}
    openapi = {"paths": {"/api/kitaplar": {"get": {}}, "/api/kitaplar/{kitap_id}": {"put": {}}}}
    assert project_integrate.missing_endpoints(spec, openapi) == [{"method": "POST", "path": "/api/uyeler/giris"}]
    assert project_integrate.page_file("Ödünç alma sayfası") == "odunc_alma_sayfasi.html"
    assert project_integrate.sample_body({"entities": [{"name": "kitap", "fields": [{"name": "stok", "type": "integer"}]}]}, "kitap") == {"stok": 1}


def test_a_page_is_held_to_what_it_is_for():
    import project_integrate

    related = [{"method": "GET"}, {"method": "POST"}, {"method": "DELETE"}]
    wanted = project_integrate.needs({"name": "not_ekleme", "description": "Yeni not ekleme formu."}, related)
    assert [m for m, _ in wanted] == ["POST"]
    assert project_integrate.page_gaps("<table></table><script>fetch('/api/notlar')</script>", wanted)
    assert not project_integrate.page_gaps("<form><input name=a></form><script>fetch('/api/notlar',{method:'POST'})</script>", wanted)


def test_misspelled_resource_paths_are_made_consistent():
    import api_paths
    import decompose

    entities = [decompose.Entity.model_validate({"name": "Etkinlik", "description": "", "fields": []}), decompose.Entity.model_validate({"name": "Katılımcı", "description": "", "fields": []})]
    raw = [("GET", "/api/etkinlikler", "Etkinlik"), ("POST", "/api/etkinliklar", "Etkinlik"), ("POST", "/api/katilimclar", "Katılımcı"), ("GET", "/api/katilimclar/{etkinlik_id}", "Katılımcı")]
    endpoints = [decompose.Endpoint(method=m, path=p, description="", entity=e) for m, p, e in raw]
    assert [e.path for e in api_paths.tidy(endpoints, entities)][:4] == ["/api/etkinlikler", "/api/etkinlikler", "/api/katilimcilar", "/api/katilimcilar/{etkinlik_id}"]
    assert api_paths.plural("kitap") == "kitaplar" and api_paths.plural("Üye") == "uyeler"


def test_field_kinds_and_failing_pages_are_read():
    import project_integrate

    assert [project_integrate.field_kind(k) for k in ("ondalıklı sayı", "tam sayı", "float", "tarih", "metin", "boolean")] == ["number", "integer", "number", "date", "string", "boolean"]
    notes = ["randevu.html: konsol hatası: TypeError", "Sayfaların hepsi tarayıcıda hatasız açıldı."]
    assert project_integrate.failing_pages(notes) == {"randevu.html": "konsol hatası: TypeError"}


def test_a_review_fix_replaces_the_file_it_fixes_instead_of_conflicting_with_it():
    """Live run, 11 Dec: three fixes of T4's page were put side by side as four pages."""
    import project_web

    kept = project_web._latest_fixes([("T4", "a"), ("T4-review-fix1", "b"), ("T4-review-fix3", "c"), ("T7", "d")])
    assert kept == [("T4-review-fix3", "c"), ("T7", "d")]


def test_the_written_service_keeps_the_documents_english_paths():
    import project_langs

    spec = {"entities": [{"name": "Book", "fields": [{"name": "title", "type": "text"}]}],
            "api_endpoints": [{"method": "POST", "path": "/api/books", "entity": "Book"}]}
    assert project_langs.resources(spec)[0]["name"] == "books"


def test_the_build_does_not_re_tidy_endpoints_the_document_names():
    import json

    import project_web

    spec = {"project_name": "k", "summary": "s", "actors": [], "entities": [{"name": "Book", "description": "", "fields": []}],
            "api_endpoints": [{"method": "POST", "path": "/api/books", "description": "", "entity": "Book"}],
            "pages": [], "non_functional": [], "open_questions": []}
    got = project_web._spec({"spec": json.dumps(spec), "document": "5.1 Add a book\nPOST /api/books\n"})
    assert [(e["method"], e["path"]) for e in got["api_endpoints"]] == [("POST", "/api/books")]


def test_the_endpoint_check_does_not_send_fields_the_server_fills_in():
    """Live run, 11 Dec: the check sent created_at and wanted it back, so the agent made the client send it and every form failed."""
    import project_integrate

    spec = {"entities": [{"name": "Book", "fields": [{"name": "id", "type": "int"}, {"name": "title", "type": "string"},
                                                     {"name": "created_at", "type": "datetime"}]}]}
    assert set(project_integrate.sample_body(spec, "Book")) == {"title"}


def test_the_template_page_uses_the_documents_path_and_leaves_server_fields_out():
    import crud_page

    spec = {"entities": [{"name": "Book", "fields": [{"name": "id", "type": "int"}, {"name": "title", "type": "string"},
                                                     {"name": "created_at", "type": "datetime"}]}],
            "api_endpoints": [{"method": "POST", "path": "/api/books", "entity": "Book"}]}
    section = crud_page._section(spec, spec["entities"][0])
    assert section["list"] == "/api/books"
    assert [f["name"] for f in section["fields"]] == ["title"]


def test_a_requested_change_stays_on_the_model_that_fits_the_card_unless_another_is_named(monkeypatch):
    """Live run, 11 Dec: a 14B model ran half on the processor (6 of 20 GB on the card) and stalled the master."""
    import ai_team
    import project_integrate

    monkeypatch.setattr(ai_team, "installed", lambda: ["qwen2.5-coder:7b", "qwen2.5-coder:14b"])
    monkeypatch.delenv("TEAM_REVISE_MODEL", raising=False)
    token = project_integrate.REQUESTED.set(True)
    try:
        assert project_integrate._repair_model() == "qwen2.5-coder:7b"
        monkeypatch.setenv("TEAM_REVISE_MODEL", "qwen2.5-coder:14b")
        assert project_integrate._repair_model() == "qwen2.5-coder:14b"
    finally:
        project_integrate.REQUESTED.reset(token)


def test_a_requested_change_that_breaks_working_endpoints_is_undone(tmp_path, monkeypatch):
    """Live run, 11 Dec: the 7B model rewrote the whole backend for a small request and the search began to answer 500."""
    import asyncio

    import project_integrate

    (tmp_path / "backend").mkdir()
    main = tmp_path / "backend" / "main.py"
    main.write_text("ESKI", encoding="utf-8")
    rounds = iter([[], ["GET /api/books: 500"]])  # before the change: nothing failing; after it: the search fails
    monkeypatch.setattr(project_integrate, "called", lambda url, spec: next(rounds))

    class Run:
        language, spec = "", {}

        async def started(self, keep_ui=False):
            return "http://app"

        async def fixed(self, faults, gaps=None):
            main.write_text("YENI", encoding="utf-8")
            return True

        async def backend(self):
            return "http://app"

    job = {"notes": []}
    asyncio.run(project_revise._changed_backend(Run(), tmp_path, "istek", job))
    assert main.read_text(encoding="utf-8") == "ESKI"
    assert "geri alındı" in job["notes"][-1]


def test_a_new_build_sets_the_old_database_aside_instead_of_starting_on_it(tmp_path, monkeypatch):
    """Live run, 11 Dec: the old app.db kept a NOT NULL created_at column and the rebuilt code crashed inserting into it."""
    import project_web
    import workspace_builder as wb

    ws = tmp_path / "proje-1"
    (ws / ".data").mkdir(parents=True)
    (ws / ".data" / "app.db").write_bytes(b"eski")
    (ws / ".data" / "keys.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(wb, "safe_workspace_dir", lambda name: tmp_path / name)
    project_web._set_aside_old_data(1)
    assert not (ws / ".data" / "app.db").exists() and (ws / ".data" / "keys.json").exists()
    assert [p.read_bytes() for p in (ws / ".data" / "onceki").rglob("app.db")] == [b"eski"]


def test_changed_code_in_a_build_starts_on_an_empty_database(tmp_path, monkeypatch):
    """Live run, 11 Dec: a repair round's table (author, isbn NOT NULL) stayed and the next round's code could save nothing."""
    import asyncio

    import project_live
    import project_web

    (tmp_path / "backend").mkdir()
    (tmp_path / ".data").mkdir()
    main = tmp_path / "backend" / "main.py"

    async def started(*args, **kwargs):
        return {"url": "http://app"}

    monkeypatch.setattr(project_live, "start", started)
    run = project_web._Run({}, tmp_path, {}, {"name": "x"}, {}, building=True)
    main.write_text("v1", encoding="utf-8")
    asyncio.run(run._start(False))
    (tmp_path / ".data" / "bookstore.db").write_bytes(b"v1 tablolari")
    asyncio.run(run._start(False))  # same code: the data stays
    assert (tmp_path / ".data" / "bookstore.db").exists()
    main.write_text("v2", encoding="utf-8")
    asyncio.run(run._start(False))
    assert not (tmp_path / ".data" / "bookstore.db").exists()


def test_definitions_a_merge_dropped_are_taken_back_from_the_agents_versions():
    """Live run, 11 Dec (Task Manager): merging two agents' main.py lost the Pydantic models one of them wrote."""
    import ast

    import project_web

    first = "from pydantic import BaseModel\n\nclass ProjectCreate(BaseModel):\n    name: str\n\nLIMIT = 100\n"
    second = "from fastapi import FastAPI\napp = FastAPI()\n\n@app.post('/p')\ndef p(body: ProjectCreate):\n    return body.name[:LIMIT]\n"
    merged = project_web._restore_missing(second, [("T3", first), ("T4", second)])
    compile(merged, "main.py", "exec")
    assert not project_web._undefined(ast.parse(merged))
    assert "class ProjectCreate" in merged and "from pydantic import BaseModel" in merged and "LIMIT = 100" in merged
    assert project_web._restore_missing(merged, [("T3", first)]) == merged


_BOOK_PAGES = [{"name": "Add Book"}, {"name": "Search Books"}]


@pytest.mark.parametrize("wish,expected", [
    ("Yalnızca add_book.html sayfasını değiştir: data.books kullan. Başka hiçbir sayfayı değiştirme.", ["add_book.html"]),
    ("search_books.html (Search Books sayfası): fetch('/api/books?search=' + metin) olsun.", ["search_books.html"]),
    ("Add a Book sayfasına liste ekle", ["add_book.html"]),
    ("add_book.html'de butonu yeşil yap ama yazısını değiştirme", ["add_book.html"]),
    ("add_book.html'e liste ekle, search_books.html'e dokunma", ["add_book.html"]),
    ("Search Books sayfasına dokunma, arka planı mavi yap", ["add_book.html"]),
    ("Arka planı mavi yap", ["add_book.html", "search_books.html"]),
    ("about.html sayfasına e-posta ekle", []),
])
def test_a_requested_page_change_is_for_the_pages_it_names(wish, expected):
    assert project_revise._named_pages(wish, _BOOK_PAGES) == expected


def test_a_requested_change_leaves_the_other_pages_as_they_were(tmp_path, monkeypatch):
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "add_book.html").write_text("<p>ekle</p>", encoding="utf-8")
    (ui / "search_books.html").write_text("<p>ara</p>", encoding="utf-8")
    asked = {}

    async def written(ws_dir, spec, drafts, said, failed):
        asked.update(failed)
        for file in failed:
            (ui / file).write_text("<p>yeni</p>", encoding="utf-8")

    class Run:
        def __init__(self):
            self.spec, self.seen = {"pages": _BOOK_PAGES}, None

        async def started(self):
            return "url"

        async def pages_checked(self, url, drafts):  # the browser check replaces a page it finds faulty, asked for or not
            (ui / "search_books.html").write_text("<p>platform sayfası</p>", encoding="utf-8")
            return url

    monkeypatch.setattr(project_revise.project_integrate, "write_pages", written)
    job = {"notes": ["search_books.html: ajanın sayfası denemelerde başarısız oldu"]}
    asyncio.run(project_revise._changed_pages(Run(), tmp_path, "add_book.html'e liste ekle", job))
    assert list(asked) == ["add_book.html"]
    assert (ui / "add_book.html").read_text(encoding="utf-8") == "<p>yeni</p>"
    assert (ui / "search_books.html").read_text(encoding="utf-8") == "<p>ara</p>"
    assert job["notes"] == []
