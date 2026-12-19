"""A generated backend that uses a well-known name it never imported dies at start-up with NameError (`Column(Boolean)` with
Boolean left out of the sqlalchemy import). The import of such a name is added. Only names from the table below, and only
when the file binds the name nowhere itself."""

import ast
from pathlib import Path

_KNOWN = {
    "sqlalchemy": "BigInteger Boolean CheckConstraint Column Date DateTime Enum Float ForeignKey Index Integer JSON Numeric String Table Text Time UniqueConstraint create_engine desc asc func or_ and_ select",
    "sqlalchemy.orm": "Session sessionmaker relationship declarative_base",
    "pydantic": "BaseModel Field EmailStr field_validator model_validator",
    "fastapi": "FastAPI HTTPException Depends Query Body Form Request Response APIRouter status",
    "fastapi.responses": "JSONResponse HTMLResponse FileResponse RedirectResponse PlainTextResponse",
    "typing": "Any Dict List Optional Tuple Union Literal",
    "datetime": "datetime date timedelta timezone",
    "enum": "Enum IntEnum",
}
_HOME: dict[str, str] = {}
for _module, _names in _KNOWN.items():
    for _name in _names.split():
        _HOME.setdefault(_name, _module)  # the first module wins: `Enum` is sqlalchemy's only next to other sqlalchemy names


def _bound(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.alias):
            names.add((node.asname or node.name).split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


def add_missing_imports(source: Path) -> bool:
    """Adds `from module import a, b` for the known names the file uses and never binds. Whether the file changed."""
    text = source.read_text(encoding="utf-8")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in ast.walk(tree)):
        return False  # a star import may already give the name
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    missing = sorted((used - _bound(tree)) & _HOME.keys())
    if not missing:
        return False
    modules: dict[str, list[str]] = {}
    uses_sqlalchemy = "sqlalchemy" in text
    for name in missing:
        module = "enum" if name == "Enum" and not uses_sqlalchemy else _HOME[name]
        modules.setdefault(module, []).append(name)
    lines = text.splitlines(keepends=True)
    at = 0  # after the module docstring and `from __future__` imports, before everything that could use the names
    for node in tree.body:
        docstring = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
        if not (docstring or (isinstance(node, ast.ImportFrom) and node.module == "__future__")):
            break
        at = node.end_lineno or at
    added = "".join(f"from {module} import {', '.join(names)}\n" for module, names in modules.items())
    source.write_text("".join(lines[:at]) + added + "".join(lines[at:]), encoding="utf-8", newline="\n")
    return True
