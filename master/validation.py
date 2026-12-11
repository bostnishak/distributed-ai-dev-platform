"""Basic result validation for submitted task outputs (PB-33).

Validation runs synchronously when an agent submits a result. A failure updates the task's
validation_status to 'failed' and the task is requeued for a different agent.
"""

import ast
import re


def _validate_python_output(output: str, files: list[dict] | None) -> tuple[bool, str]:
    for block in _extract_python(output):
        ok, msg = _check_python_syntax(block)
        if not ok:
            return False, msg
    for f in files or ():
        if f.get("path", "").endswith(".py"):
            ok, msg = _check_python_syntax(f["content"])
            if not ok:
                return False, f"{f['path']}: {msg}"
    return True, ""


def _python_sources(output: str, files: list[dict] | None) -> list[str]:
    return [f["content"] for f in files or () if f.get("path", "").endswith(".py")] or _extract_python(output)


def _backend(output: str, files: list[dict] | None) -> str:
    sources = _python_sources(output, files)
    if not sources:
        return "Arka uç görevi Python kodu içermiyor (```python bloğu ya da .py dosyası yok)."
    if not any(re.search(r"^\s*(?:async\s+)?def \w+|@\w+\.(?:get|post|put|patch|delete)\(", s, re.MULTILINE) for s in sources):
        return "Arka uç kodunda hiç fonksiyon ya da uç nokta yok."
    return ""


def _testing(output: str, files: list[dict] | None) -> str:
    has_test = any(re.search(r"^\s*(?:async\s+)?def test_\w+", s, re.MULTILINE) for s in _python_sources(output, files))
    return "" if has_test else "Test görevi hiç test fonksiyonu (def test_...) içermiyor."


def _frontend(output: str, files: list[dict] | None) -> str:
    has_page = any(f.get("path", "").endswith(".html") for f in files or ()) or re.search(r"<(?:!doctype|html|body)\b", output, re.IGNORECASE)
    return "" if has_page else "Arayüz görevi HTML sayfası içermiyor."


def _database(output: str, files: list[dict] | None) -> str:
    text = output + "".join(f.get("content", "") for f in files or ())
    return "" if re.search(r"\bCREATE\s+TABLE\b", text, re.IGNORECASE) else "Veritabanı görevi CREATE TABLE içermiyor."


def _review(output: str, _files: list[dict] | None) -> str:
    return "" if re.search(r"^\s*(?:[-*]|\d+[.)])\s+\S", output, re.MULTILINE) else "İnceleme bulguları liste olarak yazılmamış."


_CHECKS = {"backend": _backend, "testing": _testing, "frontend": _frontend, "database": _database, "database_schema": _database, "review": _review}


def _check_type(task_type: str, output: str, files: list[dict] | None) -> str:
    """What the task's output lacks for its type ("" when it has what it must)."""
    check = _CHECKS.get(task_type)
    return check(output, files) if check else ""


def validate_result(task_type: str, output: str, files: list[dict] | None = None) -> tuple[bool, str]:
    """Returns (ok, error_message). An empty error_message means validation passed.

    Length alone is never enough: the output must hold what its task type produces (code with functions, tests, a page,
    a schema, listed findings), Python must parse, and an error the agent wrote instead of a result fails.
    """
    if not output or not output.strip():
        return False, "Boş çıktı."
    if len(output.strip()) < 20:
        return False, "Çıktı çok kısa (< 20 karakter)."
    if re.match(r"\s*(HATA|ERROR)\s*:", output):
        return False, f"Ajan sonuç yerine hata gönderdi: {output.strip()[:160]}"
    if missing := _check_type(task_type, output, files):
        return False, missing
    if task_type in ("backend", "testing"):
        return _validate_python_output(output, files)
    return True, ""


def _extract_python(text: str) -> list[str]:
    return re.findall(r"```(?:python)?\n(.*?)```", text, re.DOTALL)


def _check_python_syntax(code: str) -> tuple[bool, str]:
    try:
        ast.parse(code)
        return True, ""
    except SyntaxError as exc:
        return False, f"Python sözdizimi hatası satır {exc.lineno}: {exc.msg}"


def _fallback_extract_files(task_type: str, output: str) -> list[dict]:
    if task_type in ("backend", "testing"):
        blocks = _extract_python(output)
        default_path = "backend/main.py" if task_type == "backend" else "tests/test_generated.py"
        return [{"path": default_path, "content": blocks[0]}] if blocks else []
    if task_type == "database":
        sql_match = re.search(r"(CREATE\s+TABLE.*?;)", output, re.IGNORECASE | re.DOTALL)
        return [{"path": "database/schema.sql", "content": sql_match.group(1)}] if sql_match else []
    if task_type == "frontend":
        html_match = re.search(r"(<!DOCTYPE.*?</html>)", output, re.IGNORECASE | re.DOTALL)
        return [{"path": "frontend/index.html", "content": html_match.group(1)}] if html_match else []
    return []


def extract_files_from_output(task_type: str, output: str) -> list[dict]:
    """Try to extract named file blocks from the agent's text output."""
    files: list[dict] = []
    for m in re.finditer(r"```([a-zA-Z0-9_./\-]+\.[a-zA-Z]{1,10})\n(.*?)```", output, re.DOTALL):
        path = m.group(1).strip()
        content = m.group(2)
        if path and content.strip():
            files.append({"path": path, "content": content})
    return files if files else _fallback_extract_files(task_type, output)
