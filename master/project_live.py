"""The put-together project started for real: its FastAPI backend in the closed Docker box and its pages in front of it.

The platform's run gate serves the pages at "/" and "/ui/..." and passes every other request to the backend, so a page
that calls /books reaches the agents' API. The packages the code imports (well-known ones and those the requirements name)
are installed in a separate box with network access; the app itself runs without it.
"""

from __future__ import annotations

import asyncio
import re
import shutil
from pathlib import Path, PurePosixPath

from missing_imports import add_missing_imports
from prompt_loader import load_prompt

_DRIVERS = {"postgres": ("psycopg[binary]",), "mysql": ("pymysql",)}  # the database server the requirements ask for, reached by its driver
_ALLOWED = {"fastapi", "uvicorn", "pydantic", "sqlalchemy", "python-multipart", "jinja2", "aiosqlite", "passlib", "bcrypt", "python-jose", "email-validator"}
_LOCAL_API_RE = re.compile(r"https?://(?:localhost|127\.0\.0\.1)(?::\d+)?")
_SERVER = '''"""Starts the agents' FastAPI backend; written by the platform."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".deps"), HERE]
import uvicorn  # noqa: E402

uvicorn.run("backend.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
'''


def has_backend(files: dict[str, str]) -> bool:
    return "FastAPI(" in files.get("backend/main.py", "")


def ui_files(files: dict[str, str], name: str) -> dict[str, str]:
    """The pages under the names the gate serves them; with more than one page, "/" lists them all."""
    import project_web

    pages = {p: t for p, t in files.items() if p.endswith((".html", ".css", ".js")) and p != "index.html" and not p.startswith("ui/")}
    out = {PurePosixPath(p).name: _LOCAL_API_RE.sub("", t) for p, t in pages.items() if not p.endswith(".html")}
    html = [p for p in pages if p.endswith(".html")]
    if len(html) == 1:
        return {**out, "index.html": _LOCAL_API_RE.sub("", pages[html[0]])}
    for path in html:
        base = PurePosixPath(path)
        out[f"{base.parent.name}-{base.name}" if base.name == "index.html" else base.name] = _LOCAL_API_RE.sub("", pages[path])
    return {**out, "index.html": project_web._index([f"/ui/{n}" for n in sorted(out) if n.endswith(".html")], name)}


_CONNECT = re.compile(r"sqlite3\.connect\(((?:[^()\n]|\([^()\n]*\))*)\)")


_ROUTE = re.compile(r"^(@\w+\.(?:get|post|put|patch|delete)\(.*\)\n(?:@.*\n)*)async (def \w+\(.*?\):\n)((?:(?:[ \t]+.*)?\n)*)", re.MULTILINE)


_SQL_TEXT = re.compile(r"""(?P<q>'''|\"\"\"|'|")(?P<sql>\s*(?:SELECT|INSERT|UPDATE|DELETE|WITH)\b(?:(?!(?P=q)).)*?)(?P=q)""", re.IGNORECASE | re.DOTALL)
_TO_SERVER = re.compile(r"""\.replace\(\s*['"]\?['"]\s*,\s*['"]%s['"]\s*\)""")


_INVERTED = re.compile(r"""(if\b[^\n]*sqlite[^\n]*:[ \t]*\n(?:[ \t]*(?:#[^\n]*)?\n)*[ \t]*(\w+)\s*=\s*\2\.replace\(\s*)(['"])\?\3(\s*,\s*)(['"])%s\5""", re.IGNORECASE)


def inverted(source: Path) -> bool:
    """A helper that turns ? into %s inside its SQLite branch does the opposite of what SQLite needs; there %s becomes ?.
    Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    fixed = _INVERTED.sub(lambda m: f"{m[1]}{m[3]}%s{m[3]}{m[4]}{m[5]}?{m[5]}", text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


def placeholders(source: Path) -> bool:
    """The code writes its queries for SQLite (?) and a helper turns ? into %s for a database server; a query written with
    %s breaks on SQLite. Where such a helper exists, every %s in an SQL text becomes ?. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    if not _TO_SERVER.search(text):
        return False
    fixed = _SQL_TEXT.sub(lambda m: m[0].replace("%s", "?"), text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


_FETCHED = load_prompt("fetched_cursor.py.txt")


def buffered(source: Path) -> bool:
    """A helper that runs a query, closes the connection in `finally` and returns the cursor hands back a cursor that can no
    longer be read ('Cannot operate on a closed database' as soon as there are rows). It returns the rows read before the
    close instead, with the same fetchall/fetchone/lastrowid. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    fixed = text
    for match in re.finditer(r"^def \w+\(.*?\):\n((?:(?:[ \t]+.*)?\n)*)", text, re.MULTILINE):
        body = match[1]
        if re.search(r"^[ \t]+finally:\n(?:[ \t]*#.*\n)*[ \t]+\w+\.close\(\)", body, re.MULTILINE) and re.search(r"^[ \t]+return (\w*cur\w*)(?:,[^\n]*)?$", body, re.MULTILINE):
            mended = re.sub(r"^([ \t]+)return (\w*cur\w*)((?:,[^\n]*)?)$", r"\1return _Fetched(\2)\3", body, flags=re.MULTILINE)
            fixed = fixed.replace(body, mended, 1)
    if fixed == text:
        return False
    first = re.search(r"^(?:def|class|@)", fixed, re.MULTILINE)
    at = first.start() if first else len(fixed)
    fixed = fixed[:at] + _FETCHED.lstrip("\n") + "\n" + fixed[at:]
    source.write_text(fixed, encoding="utf-8", newline="\n")
    return True


_PERCENT = load_prompt("percent_cursor.py.txt")


def percent_marks(source: Path) -> bool:
    """A query written with %s marks (for a database server) in code that connects to SQLite fails with 500; the SQLite
    connection takes %s as a mark like ?. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    if "_PercentConnection" in text or "%s" not in text or not _CONNECT.search(text):
        return False
    fixed = _CONNECT.sub(lambda m: m[0] if "factory" in m[1] else f"sqlite3.connect({m[1]}, factory=_PercentConnection)", text)
    first = re.search(r"^(?:def|class|@)", fixed, re.MULTILINE)
    at = first.start() if first else len(fixed)
    used = re.search(r"_PercentConnection\)", fixed)
    if used:  # a connection made at import time, above the first def or class, needs the classes before the statement that makes it
        statements = [m.start() for m in re.finditer(r"^\S", fixed[:used.start()], re.MULTILINE)]
        at = min(at, statements[-1]) if statements else at
    needs_import = "" if re.search(r"^(?:import sqlite3|from sqlite3 import)", fixed, re.MULTILINE) else "import sqlite3\n\n\n"
    fixed = fixed[:at] + needs_import + _PERCENT + fixed[at:]
    source.write_text(fixed, encoding="utf-8", newline="\n")
    return True


def unblocked(source: Path) -> bool:
    """A route written as `async def` that never awaits (it calls the model or the database the blocking way) stops the
    whole app while it runs; as a plain `def` FastAPI runs it in a thread. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    fixed = _ROUTE.sub(lambda m: m[0] if re.search(r"\bawait\b|\basync (with|for)\b", m[3]) else m[1] + m[2] + m[3], text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


_ROUTE_BLOCK = re.compile(r"(@\w+\.(?:get|post|put|patch|delete)\([^\n]*?)(,\s*response_model\s*=\s*(?:List|list)\[[^\]\n]*\])([^\n]*\)\n(?:@[^\n]*\n)*(?:async\s+)?def [^\n]*\n)((?:[ \t]+[^\n]*\n|[ \t]*\n)*)")


def response_shapes(source: Path) -> bool:
    """A route declared to answer a list (response_model=List[...]) that returns a dict ({"count": n, "books": [...]})
    answers 500 on every call; the declaration is dropped so the route answers what it returns. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    fixed = _ROUTE_BLOCK.sub(lambda m: m[1] + m[3] + m[4] if re.search(r"^\s+return\s*\{", m[4], re.M) else m[0], text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


def pydantic_v2(source: Path) -> bool:
    """Pydantic 1 spellings small models still write fail on the installed Pydantic 2 at the first request: `.from_orm(row)`
    needs from_attributes, and `orm_mode = True` is ignored. A sqlite3.Row is a mapping, not an object with attributes, so
    `.from_orm(x)` becomes `.model_validate(dict(x))`, which works for both. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    fixed = re.sub(r"\.from_orm\(([^()\n]*)\)", r".model_validate(dict(\1))", text)
    fixed = re.sub(r"\borm_mode\s*=\s*True\b", "from_attributes = True", fixed)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


_EMPTY_CHECK = re.compile(r"^([ \t]*)if\s+(?:not\s+\w+|\w+\s*==\s*0|[^\n:]*fetchone\(\)\s*\[0\]\s*==\s*0)\s*:[ \t]*(#[^\n]*)?\n", re.M)


def no_sample_rows(source: Path) -> bool:
    """`if count == 0: INSERT ...` fills an empty database with made-up records at start: the user's data would sit among
    invented books. Such a block (an emptiness check whose body inserts) is switched off, the code around it stays.
    Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    out, pos = [], 0
    for m in _EMPTY_CHECK.finditer(text):
        indent = len(m[1].expandtabs())
        body_end = m.end()
        for line in re.finditer(r"[^\n]*\n?", text[m.end():]):
            row = line[0]
            if row.strip() and len(row) - len(row.lstrip()) <= indent:
                break
            body_end += len(row)
            if not row:
                break
        body = text[m.end():body_end]
        seeds = ("executemany" in body or len(re.findall(r"INSERT\s+INTO", body, re.IGNORECASE)) > 1
                 or re.search(r"örnek|ornek|sample|seed|demo", body, re.IGNORECASE))  # not the one INSERT of a save route
        if re.search(r"INSERT\s+INTO", body, re.IGNORECASE) and seeds and "def " not in body:
            out.append(text[pos:m.start()] + f"{m[1]}if False:  # platform: no made-up records on an empty database\n")
            pos = m.end()
    if not out:
        return False
    source.write_text("".join(out) + text[pos:], encoding="utf-8", newline="\n")
    return True


_FROM_IMPORT = re.compile(r"^from\s+([\w.]+)\s+import\s+\(?([^()\n]+)\)?[ \t]*$", re.M)


def unshadowed(source: Path) -> bool:
    """A later `from urllib.request import Request` hides FastAPI's Request, and FastAPI then cannot build the route
    (FastAPIError: Invalid args for response field). A name taken from fastapi or starlette is dropped from another
    module's import line; the rest of that line stays. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    web = set()
    for m in _FROM_IMPORT.finditer(text):
        if m[1].split(".")[0] in ("fastapi", "starlette"):
            web |= {part.split(" as ")[0].strip() for part in m[2].split(",") if " as " not in part}

    def keep(m: re.Match) -> str:
        if m[1].split(".")[0] in ("fastapi", "starlette"):
            return m[0]
        parts = [part.strip() for part in m[2].split(",") if part.strip()]
        left = [part for part in parts if part not in web]
        if left == parts:
            return m[0]
        return f"from {m[1]} import {', '.join(left)}" if left else ""

    fixed = _FROM_IMPORT.sub(keep, text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


_CURSOR_WITH = re.compile(r"\bwith\s+([\w.]+\.cursor\(\))\s+as\b")


def closing_cursors(source: Path) -> bool:
    """`with conn.cursor() as cur:` is psycopg's way; a sqlite3 cursor is no context manager and the app stops at
    start (TypeError: 'sqlite3.Cursor' object does not support the context manager protocol). The cursor is wrapped
    in contextlib.closing, which works for both. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    fixed = _CURSOR_WITH.sub(r'with __import__("contextlib").closing(\1) as', text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


def _connect_args(text: str) -> str | None:
    """The argument text of the first sqlite3.connect(...) call, however deeply its parentheses nest (the platform's own
    DATA_DIR rewrite nests three deep, more than _CONNECT sees)."""
    at = text.find("sqlite3.connect(")
    if at < 0:
        return None
    start = at + len("sqlite3.connect(")
    depth = 1
    for i in range(start, len(text)):
        depth += text[i] == "("
        depth -= text[i] == ")"
        if depth == 0:
            return text[start:i]
    return None


def sqlite_words(source: Path) -> bool:
    """Code that connects to SQLite but writes PostgreSQL SQL (`ILIKE`, `NOW()`) answers 500 on every such query. SQLite's
    LIKE already ignores case for ASCII and CURRENT_TIMESTAMP is its NOW(). Only SQL text is changed. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    if _connect_args(text) is None:
        return False

    def mend(m: re.Match) -> str:
        sql = re.sub(r"\bILIKE\b", "LIKE", m["sql"], flags=re.IGNORECASE)
        sql = re.sub(r"\bNOW\(\s*\)", "CURRENT_TIMESTAMP", sql, flags=re.IGNORECASE)
        return m["q"] + sql + m["q"]

    fixed = _SQL_TEXT.sub(mend, text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


def schema_applied(ws_dir: Path, source: Path) -> bool:
    """The database agent writes the tables to database/*.sql; when the backend creates none itself every query fails
    with 'no such table'. That schema is run (CREATE ... IF NOT EXISTS) on the backend's own SQLite file when the app
    starts; a failure there leaves the app as it was. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    schemas = sorted((ws_dir / "database").glob("*.sql")) if (ws_dir / "database").is_dir() else []
    connect = _connect_args(text)
    if not schemas or connect is None or re.search(r"CREATE\s+TABLE", text, re.IGNORECASE) or "_platform_schema" in text:
        return False
    sql = "\n".join(s.read_text(encoding="utf-8", errors="replace") for s in schemas)
    sql = re.sub(r"CREATE\s+TABLE\s+(?!IF\s+NOT\s+EXISTS)", "CREATE TABLE IF NOT EXISTS ", sql, flags=re.IGNORECASE)
    sql = re.sub(r"CREATE\s+(UNIQUE\s+)?INDEX\s+(?!IF\s+NOT\s+EXISTS)", r"CREATE \1INDEX IF NOT EXISTS ", sql, flags=re.IGNORECASE)
    target = _split_first(connect)[0]
    block = (f"\n\ndef _platform_schema():  # platform: the tables from database/*.sql\n    try:\n"
             f"        with sqlite3.connect({target}) as _conn:\n            _conn.executescript({sql!r})\n"
             f"    except Exception:\n        pass\n\n\n_platform_schema()\n\n\n")
    first = re.search(r"^@\w+\.(?:get|post|put|patch|delete|on_event|middleware)\b", text, re.MULTILINE)
    at = first.start() if first else len(text)
    source.write_text(text[:at] + block.lstrip("\n") + text[at:], encoding="utf-8", newline="\n")
    return True


_SETUP_NAME = re.compile(r"^(?:init|setup|create|initialize|initialise)_?(?:the_)?(?:db|database|tables|schema)$")


def known_calls(source: Path) -> bool:
    """A module-level `init_db()` whose function the model named otherwise (setup_database) stops the app at start with
    NameError. The call goes to the one setup function that exists, or is dropped when there is none. Whether the file
    changed."""
    import ast
    import builtins

    text = source.read_text(encoding="utf-8")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False
    defined = set(dir(builtins))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            defined |= {(a.asname or a.name).split(".")[0] for a in node.names}
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined.add(node.id)
    setups = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and _SETUP_NAME.match(n.name)
              and not n.args.args]
    lines = text.splitlines(keepends=True)
    changed = False
    for node in tree.body:
        if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
                and node.value.func.id not in defined and not node.value.args and node.lineno == node.end_lineno):
            line = lines[node.lineno - 1]
            name = node.value.func.id
            lines[node.lineno - 1] = (line.replace(f"{name}(", f"{setups[0]}(", 1) if len(setups) == 1 and _SETUP_NAME.match(name)
                                      else f"# platform: {name}() is defined nowhere\n")
            changed = True
    if changed:
        source.write_text("".join(lines), encoding="utf-8", newline="\n")
    return changed


_CONN_NAME = re.compile(r"^(?:get_|open_|create_)?(?:db|database|sqlite)?_?(?:conn|connection|db|database)$")


def db_helpers(source: Path) -> bool:
    """Two ways small models wire the connection wrong: `conn = get_db_connection()` on a @contextmanager function hands
    back the manager, not the connection ('has no attribute cursor'); and `Depends(get_db)` names a dependency that
    was never written (NameError). The first becomes `get_db_connection().__enter__()`; for the second a get_db that
    yields the file's own connection is added. Whether the file changed."""
    import ast

    text = source.read_text(encoding="utf-8")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    managers = {name for name, n in funcs.items() if any(getattr(d, "id", getattr(d, "attr", "")) == "contextmanager" for d in n.decorator_list)}
    lines = text.splitlines(keepends=True)
    changed = False
    in_with = {id(item.context_expr) for n in ast.walk(tree) if isinstance(n, (ast.With, ast.AsyncWith)) for item in n.items}
    for n in ast.walk(tree):
        if (isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name)
                and n.value.func.id in managers and id(n.value) not in in_with and n.lineno == n.end_lineno):
            row = lines[n.lineno - 1]
            call = f"{n.value.func.id}("
            at = row.find(call)
            end = row.find(")", at) + 1
            if at >= 0 and end > 0 and ".__enter__()" not in row:
                lines[n.lineno - 1] = row[:end] + ".__enter__()" + row[end:]
                changed = True
    depended = {m[1] for m in re.finditer(r"Depends\(\s*(\w+)\s*\)", text)}
    for name in depended & set(funcs) - managers:  # def get_db(): return get_db_connection()  ->  the manager, not a connection
        node = funcs[name]
        last = node.body[-1]
        if (isinstance(last, ast.Return) and isinstance(last.value, ast.Call) and isinstance(last.value.func, ast.Name)
                and last.value.func.id in managers and last.lineno == last.end_lineno):
            row = lines[last.lineno - 1]
            pad = row[: len(row) - len(row.lstrip())]
            call = ast.get_source_segment(text, last.value)
            lines[last.lineno - 1] = f"{pad}with {call} as _conn:\n{pad}    yield _conn\n"
            changed = True
    text = "".join(lines)
    stored = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    imported = {(a.asname or a.name) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    wanted = sorted({m[1] for m in re.finditer(r"Depends\(\s*(\w+)\s*\)", text)} - set(funcs) - stored - imported)
    makers = [name for name in funcs if _CONN_NAME.match(name) and name not in wanted]
    if wanted and makers:
        maker = makers[0]
        body = (f"    with {maker}() as conn:\n        yield conn\n" if maker in managers
                else f"    conn = {maker}()\n    try:\n        yield conn\n    finally:\n        conn.close()\n")
        block = "".join(f"def {name}():  # platform: the dependency the routes name\n{body}\n\n" for name in wanted)
        first = re.search(r"^@\w+\.(?:get|post|put|patch|delete|on_event|middleware)\b", text, re.MULTILINE)
        at = first.start() if first else len(text)
        text = text[:at] + block + text[at:]
        changed = True
    if changed:
        source.write_text(text, encoding="utf-8", newline="\n")
    return changed


_PATH_ROUTE = re.compile(r"(@\w+\.(?:get|post|put|patch|delete)\(\s*[\"'])([^\"']*)([\"'][^\n]*\)\n(?:@[^\n]*\n)*(?:async\s+)?def\s+\w+\()([^)]*)\)")


def path_names(source: Path) -> bool:
    """`@app.get("/api/projects/{id}")` over `def get_project(project_id: int)`: FastAPI takes project_id from the query
    and every such call answers 422. A path holding one placeholder the function does not name, while the function has
    exactly one unmatched `*_id`/`id` parameter, gets that parameter's name. Whether the file changed."""
    text = source.read_text(encoding="utf-8")

    def mend(m: re.Match) -> str:
        holes = re.findall(r"\{(\w+)(?::\w+)?\}", m[2])
        parts = [p.strip() for p in m[4].split(",") if p.strip()]
        params = [p.split(":")[0].split("=")[0].strip() for p in parts]
        free = [h for h in holes if h not in params]
        spare = [p.split(":")[0].strip() for p in parts if "=" not in p and re.match(r"(?:\w+_)?id\s*(?::|$)", p)
                 and p.split(":")[0].strip() not in holes]  # a parameter with a default is a query, not this hole
        if len(free) != 1 or len(spare) != 1:
            return m[0]
        return m[1] + m[2].replace("{" + free[0], "{" + spare[0], 1) + m[3] + m[4] + ")"

    fixed = _PATH_ROUTE.sub(mend, text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


_INSERT_COLS = re.compile(r"INSERT\s+(?:OR\s+\w+\s+)?INTO\s+[\"'`\[]?(\w+)[\"'`\]]?\s*\(([^()]*)\)", re.IGNORECASE)
_UPDATE_COLS = re.compile(r"UPDATE\s+[\"'`\[]?(\w+)[\"'`\]]?\s+SET\s+(.+?)(?:\bWHERE\b|[\"']{1,3}\s*[,)])", re.IGNORECASE | re.DOTALL)


def columns_reconciled(source: Path) -> bool:
    """Agents write the tables and the queries separately: a query that saves into a table the code never created, or
    into a column its CREATE TABLE left out, answers 500 ('no such table', 'no column named'). The tables and columns the
    code's INSERT and UPDATE statements name are made to exist when the app starts (after its own setup, and once more on
    startup); nothing is dropped or changed. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    connect = _connect_args(text)
    app = re.search(r"^(\w+)\s*=\s*FastAPI\(", text, re.MULTILINE)
    if connect is None or not app or "_platform_columns" in text:
        return False
    want: dict[str, list[str]] = {}
    for table, cols in _INSERT_COLS.findall(text):
        for col in cols.split(","):
            col = col.strip().strip("\"'`[]")
            if re.fullmatch(r"\w+", col):
                want.setdefault(table.lower(), []).append(col.lower())
    for table, sets in _UPDATE_COLS.findall(text):
        for col in re.findall(r"(\w+)\s*=", sets):
            want.setdefault(table.lower(), []).append(col.lower())
    stamps = [c for c in ("created_at", "updated_at") if c in text]  # read back by the routes
    want = {t: sorted(set(c) - {"id"} | set(stamps)) for t, c in want.items() if not t.startswith("sqlite_")}
    if not want:
        return False
    target = _split_first(connect)[0]
    block = "".join(["\n\ndef _platform_columns():  # platform: the tables and columns the queries save into\n    try:\n",
             f"        with sqlite3.connect({target}) as _conn:\n            for _table, _cols in {want!r}.items():\n",
             "                _conn.execute(f'CREATE TABLE IF NOT EXISTS \"{_table}\" (id INTEGER PRIMARY KEY AUTOINCREMENT)')\n",
             "                _have = {row[1].lower() for row in _conn.execute(f'PRAGMA table_info(\"{_table}\")')}\n",
             "                for _col in _cols:\n                    if _col not in _have:\n",
             "                        _conn.execute(f'ALTER TABLE \"{_table}\" ADD COLUMN \"{_col}\"')\n",
             f"    except Exception:\n        pass\n\n\n_platform_columns()\ntry:  # once more after the app's own startup setup\n    {app[1]}.router.on_startup.append(_platform_columns)\nexcept Exception:\n    pass\n"])
    source.write_text(text.rstrip("\n") + "\n" + block, encoding="utf-8", newline="\n")
    return True


def _split_first(args: str) -> tuple[str, str, str]:
    """The first call argument, the comma after it ("" when it is the only one) and the rest."""
    depth = 0
    for i, ch in enumerate(args):
        depth += ch in "([{"
        depth -= ch in ")]}"
        if ch == "," and depth == 0:
            return args[:i], ",", args[i + 1:]
    return args, "", ""


def thread_safe(source: Path) -> bool:
    """A SQLite connection opened in one thread and used by FastAPI in another fails at random, and one closed without commit()
    loses what it wrote; every connect() allows threads and commits each statement by itself (isolation_level=None). The fix
    needs no model: the arguments are added where they are missing. Whether the file changed."""
    text = source.read_text(encoding="utf-8")

    # A relative database file ("app.db", or an SQLAlchemy-style "sqlite:///app.db" that sqlite3 would open as a file named
    # "sqlite:") goes under DATA_DIR, the folder that survives a restart and goes into the downloaded ZIP; an absolute path
    # stays as it is (os.path.join keeps it).
    def safe(m: re.Match[str]) -> str:
        args = m[1]
        if "DATA_DIR" not in args and ":memory:" not in args and ":///" not in args:
            first, sep, rest = _split_first(args)
            args = f'__import__("os").path.join(__import__("os").environ.get("DATA_DIR", "."), str({first}).split(":///", 1)[-1]){sep}{rest}'
        extra = [arg for arg in ("check_same_thread=False", "isolation_level=None") if arg.split("=")[0] not in args]
        return f"sqlite3.connect({', '.join([args, *extra])})" if extra or args != m[1] else m[0]

    fixed = _CONNECT.sub(safe, text)
    if fixed != text:
        source.write_text(fixed, encoding="utf-8", newline="\n")
    return fixed != text


def _ui(ws_dir: Path, files: dict[str, str], name: str) -> None:
    ui = ws_dir / "ui"
    shutil.rmtree(ui, ignore_errors=True)
    ui.mkdir()
    for file, text in ui_files(files, name).items():
        (ui / file).write_text(text, encoding="utf-8", newline="\n")


def _packages(ws_dir: Path, document: str = "") -> list[str]:
    import workspace_requirements

    named = {p for p in workspace_requirements._third_party_imports(ws_dir) if re.search(rf"\b{re.escape(p)}\b", document, re.IGNORECASE)}
    return sorted({*_ALLOWED, *workspace_requirements.declared_packages(ws_dir), *(workspace_requirements._PIP_NAMES.get(p, p) for p in named)} - {"pytest"})


def _install(ws_dir: Path, packages: list[str]) -> None:
    """The packages into .deps; again whenever the list changed (a repair that imports a new library)."""
    import workspace_docker

    deps, wanted = ws_dir / ".deps", "\n".join(packages)
    if (deps / ".ok").is_file() and (deps / ".ok").read_text(encoding="utf-8") != wanted:
        shutil.rmtree(deps, ignore_errors=True)
    workspace_docker._pip_install(deps, packages)
    if (deps / ".ok").is_file():
        (deps / ".ok").write_text(wanted, encoding="utf-8")


async def start(ws_dir: Path, files: dict[str, str], name: str, *, keep_ui: bool = False) -> dict[str, str]:
    """{"url"} of the running app; OSError or ValueError says why it could not be started."""
    import project_run
    import workspace_builder as wb
    if not keep_ui:
        _ui(ws_dir, files, name)
    (ws_dir / "backend" / "__init__.py").write_text("", encoding="utf-8")
    for source in (ws_dir / "backend").glob("*.py"):
        thread_safe(source)
        response_shapes(source)
        pydantic_v2(source)
        unshadowed(source)
        closing_cursors(source)
        sqlite_words(source)
        known_calls(source)
        db_helpers(source)
        path_names(source)
        columns_reconciled(source)
        schema_applied(ws_dir, source)
        no_sample_rows(source)
        unblocked(source)
        inverted(source)
        placeholders(source)
        buffered(source)
        percent_marks(source)
        add_missing_imports(source)
    (ws_dir / "server.py").write_text(_SERVER, encoding="utf-8", newline="\n")
    meta = {**wb.load_workspace_meta(ws_dir), "web_database": True, "entry_point": "server.py"}
    code = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in (ws_dir / "backend").glob("*.py"))
    imported = [kind for kind, module in (("postgres", "psycopg"), ("mysql", "pymysql")) if re.search(rf"^\s*(import|from)\s+{module}\b", code, re.MULTILINE)]
    drivers = [name for kind in {str(meta.get("database") or ""), *imported} for name in _DRIVERS.get(kind, ())]  # asked for or imported by the code
    packages = sorted({*_packages(ws_dir, str(meta.get("document") or "")), *drivers})
    await asyncio.to_thread(_install, ws_dir, packages)
    if not (ws_dir / ".deps" / ".ok").is_file():
        raise OSError(f"Arka ucun paketleri kurulamadı: {', '.join(packages)}. Adı yanlış ya da PyPI'da olmayan bir paket import ediliyor olabilir.")
    (ws_dir / "requirements.txt").write_text("\n".join(packages) + "\n", encoding="utf-8")
    wb.save_workspace_meta(ws_dir, meta)
    return await asyncio.to_thread(project_run.start, ws_dir, meta)
