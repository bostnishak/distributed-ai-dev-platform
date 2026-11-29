"""Removes the server a model writes although the platform already provides one.

Refusing such an answer wasted every attempt: the local model keeps appending a `main` or `createServer`. The business
functions in the same file are fine, so only the extra server is cut out.
"""

from __future__ import annotations

import ast
import re

from panel_mend import _SKIP

_STARTS = {"node": r"^(?:const|let|var)?[ \t]*(?:\w+[ \t]*=[ \t]*)?(?:http\.)?createServer\(|^\w*server\.listen\(|^if[ \t]*\(require\.main",
           "go": r"^func main\(\)"}


def _statement_end(bare: str, start: int) -> int:
    """Index after the statement beginning at `start`: its brackets closed and no chained call following."""
    depth, opened = 0, False
    for index in range(start, len(bare)):
        char = bare[index]
        if char in "([{":
            depth, opened = depth + 1, True
        elif char in ")]}":
            depth -= 1
            if opened and depth <= 0:
                rest = bare[index + 1 :].lstrip()
                if rest.startswith((".", "(")) or (bare[index] == ")" and rest.startswith("{")):
                    continue
                semicolon = re.match(r"[ \t]*;?[ \t]*\n?", bare[index + 1 :])
                return index + 1 + (semicolon.end() if semicolon else 0)
    return len(bare)


def _cut(code: str, pattern: str) -> str:
    for _round in range(6):
        bare = _SKIP.sub(lambda m: " " * len(m.group()), code)
        found = re.search(pattern, bare, re.MULTILINE)
        if not found:
            break
        code = code[: found.start()] + code[_statement_end(bare, found.start()) :]
    return code


def _unused_go_imports(code: str) -> str:
    """Go refuses to compile an import that nothing uses, which cutting main often leaves behind."""
    block = re.search(r"^import \(\n(.*?)^\)\n", code, re.MULTILINE | re.DOTALL)
    if not block:
        return code
    rest = code[: block.start()] + code[block.end() :]
    kept = [line for line in block.group(1).split("\n") if line.strip() and (m := re.search(r'"([^"]+)"', line)) and re.search(rf"\b{m.group(1).split('/')[-1]}\.", rest)]
    return code[: block.start()] + ("import (\n" + "\n".join(kept) + "\n)\n" if kept else "") + code[block.end() :]


def _python(code: str) -> str:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code

    def is_server(node: ast.stmt) -> bool:
        if isinstance(node, ast.ClassDef):
            return any("HTTPRequestHandler" in ast.dump(base) for base in node.bases)
        text = ast.dump(node)
        main_guard = isinstance(node, ast.If) and "__name__" in ast.dump(node.test)
        return main_guard or (not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Import, ast.ImportFrom)) and ("serve_forever" in text or "HTTPServer" in text))

    lines = code.split("\n")
    for node in sorted((n for n in tree.body if is_server(n)), key=lambda n: -n.lineno):
        first = min([node.lineno, *[d.lineno for d in getattr(node, "decorator_list", [])]])
        del lines[first - 1 : node.end_lineno]
    return "\n".join(lines).rstrip() + "\n"


_JAVA_IMPORTS = ("java.util.*", "java.util.concurrent.*", "java.nio.charset.StandardCharsets", "javax.crypto.Mac", "javax.crypto.spec.SecretKeySpec", "java.security.MessageDigest")


def _java(code: str) -> str:
    """The plumbing already has `Result`; missing imports are the most frequent compile error (unused ones are harmless)."""
    code = _cut(code, r"^[ \t]*(?:(?:public|private|static)[ \t]+)*(?:record|class)[ \t]+Result\b")
    missing = "".join(f"import {name};\n" for name in _JAVA_IMPORTS if f"import {name};" not in code)
    return missing + code


def trim(code: str, language: str) -> str:
    """The code without its own server; unchanged when there is none or the language has no plumbing."""
    if language == "python":
        return _python(code)
    if language == "java":
        return _java(code)
    if language not in _STARTS:
        return code
    cut = _cut(code, _STARTS[language])
    if cut == code:
        return code
    return _unused_go_imports(cut) if language == "go" else re.sub(r"^(?:const|let|var)[ \t]+http[ \t]*=[ \t]*require\([\"']http[\"']\);?\n", "", cut, flags=re.MULTILINE)
