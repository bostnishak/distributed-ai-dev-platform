"""PB-60 / PB-61 are checked against the document itself, not left to a rule in the prompt."""

from pathlib import Path

import pytest

import doc_checks
from decompose import Entity, RequirementsSpec

pytestmark = pytest.mark.unit

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "examples"


def _doc(name: str) -> str:
    return (EXAMPLES / f"{name}.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(("name", "count"), [("klinik-randevu-sistemi", 8), ("kulup-etkinlik-yonetimi", 12), ("kutuphane-yonetim-sistemi", 7)])
def test_the_data_list_is_read_from_each_sample(name, count):
    assert len(doc_checks.data_items(_doc(name))) == count


def test_every_data_item_of_the_clinic_becomes_an_entity_with_the_documents_spelling():
    spec = RequirementsSpec(project_name="k", summary="s", actors=[], api_endpoints=[], pages=[], non_functional=[], open_questions=[],
                            entities=[Entity(name=n, description="", fields=[]) for n in ("Doktor", "Hasta", "Randevu")])
    doc_checks.checked(spec, _doc("klinik-randevu-sistemi"), Entity)
    names = [e.name for e in spec.entities]
    assert len(names) == 8 and {"Bölümler", "Çalışma saatleri", "İzinler", "Bildirim kayıtları", "Kullanıcı hesapları"} <= set(names)


def test_questions_the_document_answers_are_dropped_and_others_kept():
    spec = RequirementsSpec(project_name="k", summary="s", actors=[], entities=[], api_endpoints=[], pages=[], non_functional=[],
                            open_questions=["Bir randevu kaç dakikadır?", "Randevu iptali kaç saat önceden yapılabilir?",
                                            "Randevu hatırlatma SMS ile mi gönderilecek?", "Ödeme sistemi entegrasyonu olacak mı?"])
    doc_checks.checked(spec, _doc("klinik-randevu-sistemi"), Entity)
    assert spec.open_questions == ["Randevu hatırlatma SMS ile mi gönderilecek?", "Ödeme sistemi entegrasyonu olacak mı?"]


def test_ascii_names_a_real_model_wrote_are_not_added_twice():
    """qwen3.5 on the clinic sample (11 Dec run) wrote these names; only the two it really missed are added."""
    real = ["Bolum", "Doktor", "Isin", "Hasta", "Randevu", "KullaniciHesabi", "BildirimKayiti"]
    assert doc_checks.missing_entities(_doc("klinik-randevu-sistemi"), real) == ["Çalışma saatleri", "İzinler"]


_SPEC_TEXT = """3.2 Page 1: Add Book
Goal: the user types a book name and saves it.
3.3 Page 2: Search Books
Goal: the user finds saved books.
5.1 Add a book
POST /api/books
5.2 Search books
GET /api/books?search=<text>
5.3 Recent books
GET /api/books/recent
"""


def test_endpoints_and_pages_the_document_names_are_the_contract():
    from decompose import Endpoint, Page

    model = [Endpoint(method="POST", path="/api/booklar", description="ekle", entity="Book"),
             Endpoint(method="GET", path="/api/books?search=<text>", description="ara", entity="Book"),
             Endpoint(method="DELETE", path="/api/booklar/{id}", description="sil", entity="Book")]
    spec = RequirementsSpec(project_name="k", summary="s", actors=[], entities=[Entity(name="Book", description="", fields=[])],
                            api_endpoints=model, pages=[Page(name="Book Yönetimi", description="", entities=["Book"])], non_functional=[], open_questions=[])
    doc_checks.checked(spec, _SPEC_TEXT, Entity, Endpoint, Page)
    assert [(e.method, e.path) for e in spec.api_endpoints] == [("POST", "/api/books"), ("GET", "/api/books"), ("GET", "/api/books/recent")]
    assert [p.name for p in spec.pages] == ["Add Book", "Search Books"]  # out-of-scope delete is gone, the two pages stay two


def test_a_list_of_allowed_languages_is_not_a_request_for_the_last_one():
    import project_langs

    offered = "The team may choose the language and framework (for example Node.js/Express, Python/Flask, or Java/Spring Boot)."
    assert project_langs.wants(offered)["language"] == ""  # python, the platform's own runnable default
    assert project_langs.wants("Backend Java Spring Boot ile yazılacak.")["language"] == "java"


def test_a_sqlalchemy_url_given_to_sqlite3_is_opened_as_a_file_under_data_dir(tmp_path, monkeypatch):
    """Live run, 11 Dec (teacher's library spec): the agent wrote sqlite3.connect("sqlite:///app.db") and the app did not start."""
    import importlib.util

    import project_live

    source = tmp_path / "main.py"
    source.write_text('import os, sqlite3\nURL = os.getenv("DATABASE_URL", "sqlite:///app.db")\n'
                      'def db():\n    return sqlite3.connect(URL, check_same_thread=False)\n', encoding="utf-8")
    assert project_live.thread_safe(source)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    spec = importlib.util.spec_from_file_location("gen_main", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.db().execute("CREATE TABLE t (x)")
    assert (tmp_path / "data" / "app.db").is_file()


def test_a_plain_relative_sqlite_file_is_opened_under_data_dir(tmp_path, monkeypatch):
    """Live run, 11 Dec: sqlite3.connect("app.db") wrote into the throw-away copy, so the data was neither kept nor zipped."""
    import importlib.util

    import project_live

    source = tmp_path / "main.py"
    source.write_text('import sqlite3\nNAME = "app.db"\ndef db():\n    return sqlite3.connect(NAME)\n'
                      'def mem():\n    return sqlite3.connect(":memory:")\n', encoding="utf-8")
    assert project_live.thread_safe(source)
    assert not project_live.thread_safe(source)  # a second pass changes nothing
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    spec = importlib.util.spec_from_file_location("gen_main2", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.db().execute("CREATE TABLE t (x)")
    module.mem().execute("CREATE TABLE t (x)")
    assert (tmp_path / "data" / "app.db").is_file()


def test_a_route_declared_as_a_list_that_returns_a_dict_is_made_to_answer(tmp_path):
    """Live run, 11 Dec: four requested changes left response_model=List[...] on a route returning {count, books}: 500."""
    import project_live

    source = tmp_path / "main.py"
    source.write_text('@app.get("/api/books", response_model=List[Book])\ndef search():\n    return {"count": 0, "books": []}\n\n'
                      '@app.get("/api/books/recent", response_model=List[Book])\ndef recent():\n    return []\n', encoding="utf-8")
    assert project_live.response_shapes(source)
    text = source.read_text(encoding="utf-8")
    assert '@app.get("/api/books")\n' in text
    assert '@app.get("/api/books/recent", response_model=List[Book])' in text
    assert not project_live.response_shapes(source)


def test_the_model_sees_the_documents_api_contract_even_in_a_long_document():
    """Live run, 11 Dec: only the first 3000 characters reached the integration agent; section 5 (status codes, exact
    messages, response shapes) never did, so the rules were never followed."""
    import doc_checks

    document = "1. Intro\n" + "x" * 9000 + "\n5. Interface\nPOST /api/books\nEmpty title 400 { \"error\": \"Book name cannot be empty.\" }\n" + "y" * 4000 + "\nDüzeltme isteği: son"
    seen = doc_checks.for_model(document)
    assert len(seen) <= 10100 and "Book name cannot be empty." in seen and "Düzeltme isteği: son" in seen and seen.startswith("1. Intro")
    assert doc_checks.for_model("kısa belge") == "kısa belge"


def test_pydantic_1_spellings_are_made_to_work_on_pydantic_2(tmp_path):
    """Live run, 11 Dec: Book.from_orm(row) on a sqlite3.Row answered 500 on every save and list."""
    import sqlite3

    import project_live

    source = tmp_path / "main.py"
    source.write_text("from pydantic import BaseModel\nclass Book(BaseModel):\n    id: int\n    title: str\n    class Config:\n"
                      "        orm_mode = True\ndef one(row):\n    return Book.from_orm(row)\n", encoding="utf-8")
    assert project_live.pydantic_v2(source)
    namespace = {}
    exec(compile(source.read_text(encoding="utf-8"), "main.py", "exec"), namespace)
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT 1 AS id, 'Dune' AS title").fetchone()
    assert namespace["one"](row).title == "Dune"
    assert not project_live.pydantic_v2(source)


def test_made_up_records_on_an_empty_database_are_switched_off_but_a_save_is_not(tmp_path):
    """Live run, 11 Dec: the agents' code put three invented books into every new database and the build stopped on it."""
    import project_live

    source = tmp_path / "main.py"
    source.write_text(
        "def init(cur):\n    cur.execute('SELECT COUNT(*) FROM books')\n    count = cur.fetchone()[0]\n    if count == 0:\n"
        "        rows = [('1984',), ('Dune',)]\n        cur.executemany('INSERT INTO books (title) VALUES (?)', rows)\n    return cur\n\n"
        "def save(cur, title):\n    existing = cur.execute('SELECT 1 FROM books WHERE title = ?', (title,)).fetchone()\n"
        "    if not existing:\n        cur.execute('INSERT INTO books (title) VALUES (?)', (title,))\n", encoding="utf-8")
    assert project_live.no_sample_rows(source)
    text = source.read_text(encoding="utf-8")
    compile(text, "main.py", "exec")
    assert "if False:" in text and "    if not existing:\n" in text  # the save route keeps its insert
    assert not project_live.no_sample_rows(source)


def test_a_later_import_no_longer_hides_fastapis_request(tmp_path):
    """Live run, 11 Dec: `from urllib.request import Request, urlopen` after FastAPI's Request stopped the app at start."""
    import project_live

    source = tmp_path / "main.py"
    source.write_text("from fastapi import FastAPI, HTTPException, Request\nimport sqlite3\n"
                      "from urllib.request import Request, urlopen, URLError\nfrom urllib.request import Request\n",
                      encoding="utf-8")
    assert project_live.unshadowed(source)
    text = source.read_text(encoding="utf-8")
    assert "from fastapi import FastAPI, HTTPException, Request\n" in text
    assert "from urllib.request import urlopen, URLError\n" in text and text.count("Request") == 1
    assert not project_live.unshadowed(source)


def test_a_sqlite_cursor_used_as_a_context_manager_works(tmp_path):
    """Live run, 11 Dec: `with conn.cursor() as cursor:` stopped the app at start on sqlite3."""
    import project_live

    source = tmp_path / "main.py"
    source.write_text("import sqlite3\ndef run(sql):\n    conn = sqlite3.connect(':memory:')\n"
                      "    with conn.cursor() as cursor:\n        cursor.execute(sql)\n        return cursor.fetchall()\n",
                      encoding="utf-8")
    assert project_live.closing_cursors(source)
    namespace = {}
    exec(compile(source.read_text(encoding="utf-8"), "main.py", "exec"), namespace)
    assert namespace["run"]("SELECT 1") == [(1,)]
    assert not project_live.closing_cursors(source)


def test_the_database_agents_schema_is_run_and_postgres_words_work_on_sqlite(tmp_path, monkeypatch):
    """Live run, 11 Dec: the backend created no table (database/schema.sql was never run) and used NOW() and ILIKE."""
    import project_live

    (tmp_path / "backend").mkdir()
    (tmp_path / "database").mkdir()
    (tmp_path / "database" / "schema.sql").write_text(
        "CREATE TABLE Books (\n    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    title TEXT NOT NULL,\n"
        "    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP\n);", encoding="utf-8")
    source = tmp_path / "backend" / "main.py"
    source.write_text(
        "import os, sqlite3\nfrom fastapi import FastAPI\napp = FastAPI()\n"
        "def db():\n    return sqlite3.connect(os.environ.get('DATA_DIR', '.') + '/app.db')\n\n"
        "@app.get('/x')\ndef x(q):\n    c = db()\n    c.execute(\"INSERT INTO books (title, created_at) VALUES (?, NOW())\", ('Dune',))\n"
        "    return c.execute(\"SELECT title FROM books WHERE title ILIKE ?\", (q,)).fetchall()\n", encoding="utf-8")
    assert project_live.sqlite_words(source)
    assert project_live.schema_applied(tmp_path, source)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    namespace = {}
    exec(compile(source.read_text(encoding="utf-8"), "main.py", "exec"), namespace)
    assert namespace["x"]("%DUNE%") == [("Dune",)]
    assert not project_live.schema_applied(tmp_path, source) and not project_live.sqlite_words(source)


def test_an_undefined_setup_call_and_a_misnamed_path_hole_are_mended(tmp_path):
    """Live run, 11 Dec (Task Manager): init_db() was defined as setup_database(), and /api/projects/{id} sat over
    def get_project(project_id: int), so the app did not start and every single-record call would have answered 422."""
    import project_live

    source = tmp_path / "main.py"
    source.write_text(
        "from fastapi import FastAPI\napp = FastAPI()\nCALLS = []\ndef setup_database():\n    CALLS.append(1)\n\ninit_db()\n\n"
        "@app.get(\"/api/projects/{id}\")\ndef get_project(project_id: int):\n    return {\"id\": project_id}\n\n"
        "@app.get(\"/api/tasks/{id}\")\ndef get_task(task_id: int, project_id: int = None):\n    return {\"id\": task_id}\n\n"
        "@app.get(\"/api/stats/{id}\")\ndef stats(id: int):\n    return {}\n", encoding="utf-8")
    assert project_live.known_calls(source) and project_live.path_names(source)
    text = source.read_text(encoding="utf-8")
    assert "\nsetup_database()\n" in text
    assert '"/api/projects/{project_id}"' in text and '"/api/tasks/{task_id}"' in text and '"/api/stats/{id}"' in text
    namespace = {}
    exec(compile(text, "main.py", "exec"), namespace)
    assert namespace["CALLS"] == [1]
    assert not project_live.known_calls(source) and not project_live.path_names(source)


def test_a_context_manager_connection_used_plainly_and_a_missing_dependency_are_wired(tmp_path):
    """Live run, 11 Dec (Task Manager): conn = get_db_connection() on a @contextmanager stopped the app, and the routes
    used Depends(get_db) that was never defined."""
    import project_live

    source = tmp_path / "main.py"
    source.write_text(
        "import sqlite3\nfrom contextlib import contextmanager\nfrom fastapi import Depends, FastAPI\napp = FastAPI()\n"
        "@contextmanager\ndef get_db_connection():\n    conn = sqlite3.connect(':memory:')\n    yield conn\n    conn.close()\n\n"
        "def setup():\n    conn = get_db_connection()\n    return conn.cursor().execute('SELECT 1').fetchone()\n\n"
        "@app.get('/x')\ndef x(db=Depends(get_db)):\n    return db.execute('SELECT 2').fetchone()\n", encoding="utf-8")
    assert project_live.db_helpers(source)
    namespace = {}
    exec(compile(source.read_text(encoding="utf-8"), "main.py", "exec"), namespace)
    assert namespace["setup"]() == (1,)
    dependency = namespace["get_db"]()
    assert next(dependency).execute("SELECT 2").fetchone() == (2,)
    assert not project_live.db_helpers(source)


def test_the_design_section_reaches_the_page_writer_and_a_page_without_its_colors_is_sent_back():
    """Live run, 11 Dec (Task Manager): the pages used none of the document's ten colors; the writer never saw them."""
    import doc_checks
    import project_integrate

    document = ("# App\n## 6. Pages\n- P-1 index\n## 7. Design\n- Color palette: primary #2563EB, background #f8fafc, "
                "text #0F172A, danger #DC2626.\n- Font: \"Inter\".\n## 8. Acceptance Criteria\n- AC-1\n")
    design = doc_checks.design_text(document)
    assert design.startswith("## 7. Design") and "Inter" in design and "Acceptance" not in design
    assert doc_checks.palette(design) == ["#2563EB", "#F8FAFC", "#0F172A", "#DC2626"]
    spec = {"design": design}
    assert project_integrate.design_gaps("<style>body{color:#000}</style>", spec)
    assert not project_integrate.design_gaps("<style>:root{--p:#2563eb;--bg:#F8FAFC;--t:#0f172a}</style>", spec)
    assert not project_integrate.design_gaps("<p>x</p>", {})


def test_a_dependency_returning_the_context_manager_yields_the_connection(tmp_path):
    """Live run, 11 Dec (Task Manager): def get_db(): return get_db_connection() handed the routes the manager."""
    import project_live

    source = tmp_path / "main.py"
    source.write_text(
        "import sqlite3\nfrom contextlib import contextmanager\nfrom fastapi import Depends, FastAPI\napp = FastAPI()\n"
        "@contextmanager\ndef get_db_connection():\n    conn = sqlite3.connect(':memory:')\n    yield conn\n    conn.close()\n\n"
        "def get_db():\n    return get_db_connection()\n\n@app.get('/x')\ndef x(db=Depends(get_db)):\n    return 1\n", encoding="utf-8")
    assert project_live.db_helpers(source)
    namespace = {}
    exec(compile(source.read_text(encoding="utf-8"), "main.py", "exec"), namespace)
    assert next(namespace["get_db"]()).execute("SELECT 3").fetchone() == (3,)


def test_tables_and_columns_the_queries_save_into_are_made_to_exist(tmp_path, monkeypatch):
    """Live run, 11 Dec (Task Manager): the code inserted into `projects`, which it never created, and into tasks columns
    its own CREATE TABLE left out. The connect call is the platform's DATA_DIR rewrite, nested three parentheses deep."""
    import sqlite3

    import project_live

    source = tmp_path / "main.py"
    source.write_text(
        "import sqlite3\nfrom fastapi import FastAPI\nDB = 'app.db'\n"
        "def conn():\n    return sqlite3.connect(__import__(\"os\").path.join(__import__(\"os\").environ.get(\"DATA_DIR\", \".\"), str(DB)))\n"
        "with conn() as c:\n    c.execute('CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, status TEXT)')\n"
        "app = FastAPI()\n"
        "def add(name):\n    with conn() as c:\n        c.execute(\"INSERT INTO projects (name, description) VALUES (?, ?)\", (name, ''))\n"
        "        c.execute(\"INSERT INTO tasks (project_id, title, status) VALUES (?, ?, ?)\", (1, 't', 'todo'))\n"
        "        return c.execute('SELECT name, created_at FROM projects').fetchall()\n", encoding="utf-8")
    assert project_live.columns_reconciled(source)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    namespace = {}
    exec(compile(source.read_text(encoding="utf-8"), "main.py", "exec"), namespace)
    assert namespace["add"]("Website") == [("Website", None)]
    cols = [r[1] for r in sqlite3.connect(tmp_path / "app.db").execute("PRAGMA table_info(tasks)")]
    assert {"status", "project_id", "title", "created_at"} <= set(cols)
    assert not project_live.columns_reconciled(source)


def test_a_revision_takes_only_the_functions_it_names_from_the_models_answer():
    """Live run, 11 Dec (Task Manager): a 7B model asked to change create_task rewrote the file and broke the other routes."""
    import project_integrate

    old = "import os\n\n\ndef list_tasks():\n    return [1]\n\n\n@app.post('/t')\ndef create_task(t):\n    return 1\n"
    new = "import os\nimport re\n\n\ndef list_tasks():\n    return 'broken'\n\n\n@app.post('/t')\ndef create_task(t):\n    return re.sub('a', 'b', 'a')\n"
    merged = project_integrate.spliced(old, new, "Yalnızca create_task fonksiyonunu değiştir")
    assert "return [1]" in merged and "'broken'" not in merged and "re.sub" in merged and "import re" in merged
    assert project_integrate.spliced(old, new, "bir şey değiştir") == ""


def test_the_probe_body_follows_the_path_not_a_wrong_entity_tag():
    """Live run, 11 Dec (Task Manager): every /api/tasks route was tagged entity Project, so the probe sent a project's fields
    to POST /api/tasks and a correct revision was rolled back as 'broken'."""
    import project_integrate

    spec = {"entities": [{"name": "Project", "fields": [{"name": "name", "type": "string"}]},
                         {"name": "Task", "fields": [{"name": "title", "type": "string"}]}]}
    assert set(project_integrate.sample_body(spec, "Project", "tasks")) == {"title"}


def test_the_documents_contract_is_read_and_probed_against_the_running_app():
    """Live run, 11 Dec (Task Manager): the app answered 201 to an empty name and returned a bare list where the document
    wrote {count, projects}; the platform's probe only asked whether endpoints answer, so nothing told the integrator."""
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient

    import contract_probe
    import project_integrate

    document = (
        '## 5. API\n### 5.1 GET /api/projects\n200: {"count": n, "projects": [{"id", "name"}]}\n'
        '### 5.2 POST /api/projects\nBody: {"name": "Website", "description": "Q1"}\n201: {"id", "name", "created_at"}\nErrors:\n'
        '- 400 {"error": "Project name cannot be empty."}\n- 409 {"error": "This project already exists."}\n'
        '### 5.3 GET /api/projects/{id}\n200: the project. 404 {"error": "Project not found."}\n## 6. Pages\n')
    contract = contract_probe.parse(document)
    assert [(e["method"], e["path"], e["status"], e["keys"]) for e in contract][:2] == [
        ("GET", "/api/projects", 200, ["count", "projects"]), ("POST", "/api/projects", 201, ["id", "name", "created_at"])]
    assert contract[1]["errors"] == [(400, "Project name cannot be empty."), (409, "This project already exists.")]

    def app(strict: bool) -> TestClient:
        api, rows = FastAPI(), []

        @api.get("/api/projects")
        def listing():
            return {"count": len(rows), "projects": rows} if strict else rows

        @api.post("/api/projects")
        def create(body: dict):
            name = (body.get("name") or "").strip()
            if strict and not name:
                return JSONResponse({"error": "Project name cannot be empty."}, 400)
            if strict and any(r["name"].lower() == name.lower() for r in rows):
                return JSONResponse({"error": "This project already exists."}, 409)
            rows.append({"id": len(rows) + 1, "name": name, "created_at": "now"})
            return JSONResponse(rows[-1], 201)

        @api.get("/api/projects/{pid}")
        def one(pid: int):
            found = [r for r in rows if r["id"] == pid]
            return found[0] if found else JSONResponse({"error": "Project not found."}, 404)

        return TestClient(api)

    spec = {"entities": [{"name": "Project", "fields": [{"name": "name", "type": "string"}]}]}
    assert contract_probe.faults(app(True), contract, spec, project_integrate.sample_body) == []
    found = contract_probe.faults(app(False), contract, spec, project_integrate.sample_body)
    assert any("düz liste" in line for line in found) and any("cannot be empty" in line for line in found) and any("already exists" in line for line in found)


def test_a_fault_is_traced_to_the_function_that_serves_the_route():
    import project_revise

    routes = project_revise._route_functions('@app.get("/api/tasks/{task_id}")\ndef one(task_id: int): ...\n@app.post("/api/tasks")\nasync def make(): ...\n')
    assert project_revise._fault_function("GET /api/tasks/{id}: belge 200", routes) == "one"
    assert project_revise._fault_function("POST /api/tasks: 500", routes) == "make"
    assert project_revise._fault_function("DELETE /api/tasks/3: 404", routes) == ""
