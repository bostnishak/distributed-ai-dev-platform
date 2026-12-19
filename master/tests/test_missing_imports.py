"""A well-known name the generated backend forgot to import gets its import; other names are left alone."""

import pytest

from missing_imports import add_missing_imports

pytestmark = pytest.mark.unit


def _repair(tmp_path, code):
    source = tmp_path / "main.py"
    source.write_text(code, encoding="utf-8")
    changed = add_missing_imports(source)
    text = source.read_text(encoding="utf-8")
    compile(text, "main.py", "exec")
    return changed, text


def test_boolean_left_out_of_the_sqlalchemy_import(tmp_path):
    code = "from sqlalchemy import Column, Integer\nfrom sqlalchemy.orm import declarative_base\n\nBase = declarative_base()\n\n\nclass E(Base):\n    __tablename__ = 'e'\n    id = Column(Integer, primary_key=True)\n    ok = Column(Boolean, default=False)\n"
    changed, text = _repair(tmp_path, code)
    assert changed and text.startswith("from sqlalchemy import Boolean\n")


def test_import_goes_below_the_docstring_and_future_import(tmp_path):
    changed, text = _repair(tmp_path, '"""doc"""\nfrom __future__ import annotations\n\nx: Optional[int] = None\ny = List\n')
    assert changed and text.splitlines()[2] == "from typing import List, Optional"


@pytest.mark.parametrize("code", [
    "from sqlalchemy import Boolean\nx = Boolean\n",
    "def String():\n    pass\n\n\nString()\n",
    "from sqlalchemy import *\nx = Boolean\n",
    "x = bulunmayan_ad\n",
    "def broken(:\n",
])
def test_nothing_is_added(tmp_path, code):
    source = tmp_path / "main.py"
    source.write_text(code, encoding="utf-8")
    assert add_missing_imports(source) is False and source.read_text(encoding="utf-8") == code
