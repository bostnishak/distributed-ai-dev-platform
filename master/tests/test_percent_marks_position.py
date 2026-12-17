"""The %s-mark classes are defined before the connection that uses them, also when it is made at import time."""

import pytest

import project_live

pytestmark = pytest.mark.unit

_APP = '''import os
import sqlite3
from fastapi import FastAPI

app = FastAPI()

if os.getenv("DATABASE_URL", "sqlite").startswith("sqlite"):
    conn = sqlite3.connect("app.db", check_same_thread=False)

    def run(sql, args=()):
        return conn.execute(sql, args).fetchall()

    run("INSERT INTO bugs (name) VALUES (%s)", ("a",))


class Bug:
    pass
'''


def test_classes_come_before_an_import_time_connection(tmp_path):
    source = tmp_path / "main.py"
    source.write_text(_APP, encoding="utf-8")
    assert project_live.percent_marks(source)
    text = source.read_text(encoding="utf-8")
    assert text.index("class _PercentConnection") < text.index("factory=_PercentConnection")
    compile(text, "main.py", "exec")


def test_sqlite3_is_imported_when_the_file_only_imports_it_inside_a_block(tmp_path):
    source = tmp_path / "main.py"
    source.write_text(_APP.replace("import sqlite3\n", "", 1).replace("    conn = ", "    import sqlite3\n    conn = ", 1), encoding="utf-8")
    assert project_live.percent_marks(source)
    text = source.read_text(encoding="utf-8")
    assert text.index("import sqlite3") < text.index("class _PercentCursor")


def test_a_connection_inside_a_function_keeps_the_classes_above_the_first_def(tmp_path):
    source = tmp_path / "main.py"
    source.write_text("import sqlite3\n\n\ndef db():\n    return sqlite3.connect('a.db')\n\n\ndef add(c):\n    c.execute('INSERT INTO t VALUES (%s)', (1,))\n", encoding="utf-8")
    assert project_live.percent_marks(source)
    text = source.read_text(encoding="utf-8")
    assert text.index("class _PercentConnection") < text.index("def db")
    assert project_live.percent_marks(source) is False
