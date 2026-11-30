"""Mends unbalanced brackets in a generated screen.

The most frequent defect of the local model in deeply nested calls is one bracket too many, too few or in the wrong
order. Every candidate repair is accepted only when `node --check` accepts the whole file.
"""

from __future__ import annotations

import difflib
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

_log = logging.getLogger(__name__)
_PAIRS = {"(": ")", "[": "]", "{": "}"}
_MAX_CHECKS = 40
# strings, template literals, comments and regular expressions: brackets inside them do not count
_SKIP = re.compile(r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`|//[^\n]*|/\*.*?\*/|(?<=[(,=:\[!&|?{};])\s*/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n])*/""", re.DOTALL)


def parses(code: str) -> bool | None:
    """Whether the code is syntactically valid; None when no node is installed to say."""
    node = shutil.which("node")
    if not node:
        return None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "screen.js"
        path.write_text(code, encoding="utf-8")
        try:
            return subprocess.run([node, "--check", str(path)], capture_output=True, timeout=20, check=False).returncode == 0  # noqa: S603, RUF100  # own temporary file
        except (OSError, subprocess.TimeoutExpired) as exc:
            _log.warning("sözdizimi denetimi yapılamadı: %s", exc)
            return None


def _mismatch(code: str) -> tuple[int, list[str]]:
    """Position of the first closing bracket that does not fit (len(code) if none) and what is still open there."""
    bare = _SKIP.sub(lambda m: " " * len(m.group()), code)
    open_: list[str] = []
    for position, char in enumerate(bare):
        if char in _PAIRS:
            open_.append(_PAIRS[char])
        elif char in ")]}":
            if not open_ or open_[-1] != char:
                return position, open_
            open_.pop()
    return len(code), open_


def _variants(candidate: str) -> list[str]:
    """Ways to repair the first bracket that does not fit, most likely first."""
    position, open_ = _mismatch(candidate)
    if position == len(candidate):
        return [candidate.rstrip() + "".join(reversed(open_)) + ";\n"] if open_ else []
    extra = candidate[:position] + candidate[position + 1 :]  # one bracket too many
    if not open_:
        return [extra]
    missing = ""
    while len(missing) < len(open_) and open_[-1 - len(missing)] != "}":
        missing += open_[-1 - len(missing)]
    ends = [m.start() for m in re.finditer(";", candidate[:position])][-4:]  # they may belong before an earlier semicolon
    earlier = [candidate[:at] + missing + candidate[at:] for at in reversed(ends) if missing]
    return [candidate[:position] + open_[-1] + candidate[position:], *earlier, extra]


def mend(code: str) -> str:
    """The code with its brackets balanced, or unchanged when that does not make it valid."""
    if parses(code) is not False:
        return code
    first = re.search(r"^[ \t]*const db = ui\.state;[^\n]*\n", code, re.MULTILINE)
    if first:
        single = code[: first.end()] + re.sub(r"^[ \t]*const db = ui\.state;[^\n]*\n", "", code[first.end() :], flags=re.MULTILINE)
        if single != code and parses(single):
            return single
    commas = re.sub(r";(?=[ \t]*[A-Za-z_]\w*[ \t]*:[ \t'\"`\w])", ",", code)  # `{ style: a; class: b }`
    if commas != code and parses(commas):
        return commas
    queue, checks = [commas], 0
    while queue and checks < _MAX_CHECKS:
        variant = queue.pop(0)
        for repaired in _variants(variant):
            checks += 1
            if parses(repaired):
                return repaired
            if checks >= _MAX_CHECKS:
                break
            queue.append(repaired)
    return code


_DECLARED = re.compile(r"\b(?:const|let|var|function)\s+([A-Za-z_]\w*)|\(?\s*([A-Za-z_]\w*)\s*\)?\s*=>|[(,]\s*([A-Za-z_]\w*)\s*(?=[,)][^()]*\)?\s*=>)")


def misspelled(code: str, problems: str) -> str | None:
    """The code with a misspelled name ("x is not defined") replaced by the declared name it resembles; None if none does."""
    found = re.search(r"\b([A-Za-z_]\w{3,}) is not defined", problems)
    if not found:
        return None
    wrong = found.group(1)
    names = {name for groups in _DECLARED.findall(code) for name in groups if name and name != wrong}
    close = difflib.get_close_matches(wrong, sorted(names), n=1, cutoff=0.75)
    return re.sub(rf"(?<![.\w]){wrong}\b(?!\s*:)", close[0], code) if close else None
