"""Checks and edits of project_integrate that stand alone: the design section, a revision spliced into the old file."""
from __future__ import annotations

import re
from typing import Any

_FETCH_CALL = re.compile(r"""fetch\(\s*([`'"])(/(?!ui/)[^`'"]*)\1\s*(\)|,\s*\{(?:[^{}]|\{[^{}]*\})*\})""")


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

    def span(node: ast.AST) -> tuple[int, int]:
        first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
        return first - 1, node.end_lineno

    old_lines, new_lines = old.splitlines(keepends=True), new.splitlines(keepends=True)
    edits = []
    for name in named:
        a, b = span(old_defs[name])
        c, d = span(new_defs[name])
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
        added = [i + "\n" for i in imports] + ["\n" + "".join(new_lines[span(n)[0]:span(n)[1]]) + "\n" for n in extra]
        lines[at:at] = added
        merged = "".join(lines)
    try:
        ast.parse(merged)
    except SyntaxError:
        return ""
    return merged


def design_gaps(html: str, spec: dict[str, Any]) -> list[str]:
    """A page that uses none of the document's colors ignored its design section."""
    import doc_checks

    colors = doc_checks.palette(spec.get("design", ""))
    used = [c for c in colors if c.lower() in html.lower()]
    if colors and len(used) < min(3, len(colors)):
        return [f"belgedeki renk paleti kullanılmamış (en az şunlar CSS'te olmalı: {', '.join(colors[:6])})"]
    return []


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
