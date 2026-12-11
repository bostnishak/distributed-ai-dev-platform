"""Helpers of project_web that stand alone: names a merge dropped, and the old database set aside."""
from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path


def _undefined(tree) -> set[str]:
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
