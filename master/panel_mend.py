"""Mends unbalanced brackets in a generated screen.

The most frequent defect of the local model in deeply nested calls is one bracket too many, too few or in the wrong
order. Every candidate repair is accepted only when `node --check` accepts the whole file.
"""

from __future__ import annotations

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


def mend(code: str) -> str:
    """The code with its brackets balanced, or unchanged when that does not make it valid."""
    if parses(code) is not False:
        return code
    queue, checks = [code], 0
    for _round in range(6):
        following: list[str] = []
        for candidate in queue:
            position, open_ = _mismatch(candidate)
            if position == len(candidate):
                if not open_:
                    continue
                variants = [candidate.rstrip() + "".join(reversed(open_)) + ";\n"]
            else:
                variants = [candidate[:position] + candidate[position + 1 :]]  # one bracket too many
                if open_:
                    variants.insert(0, candidate[:position] + open_[-1] + candidate[position:])  # one missing
                    # or the missing ones belong before an earlier statement's semicolon
                    missing = ""
                    while len(missing) < len(open_) and open_[-1 - len(missing)] != "}":
                        missing += open_[-1 - len(missing)]
                    ends = [m.start() for m in re.finditer(";", candidate[:position])][-4:]
                    variants[1:1] = [candidate[:at] + missing + candidate[at:] for at in reversed(ends) if missing]
            for variant in variants:
                checks += 1
                if parses(variant):
                    return variant
                following.append(variant)
                if checks >= _MAX_CHECKS:
                    return code
        queue = following
        if not queue:
            break
    return code
