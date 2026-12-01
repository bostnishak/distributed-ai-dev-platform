"""A repair given as "find these lines, put these instead", so a long page is not written out again for a small fault.

Every piece must be found exactly once (indentation may differ); otherwise nothing is changed.
"""

from __future__ import annotations

import re

_PIECE_RE = re.compile(r"^<{5,} ?ARA[^\n]*\n(.*?)^={5,}[^\n]*\n(.*?)^>{5,}[^\n]*$", re.MULTILINE | re.DOTALL)


def _spot(lines: list[str], wanted: list[str]) -> int:
    """Where the wanted lines stand, compared without indentation; -1 unless there is exactly one such place."""
    bare = [line.strip() for line in wanted]
    found = [i for i in range(len(lines) - len(bare) + 1) if [line.strip() for line in lines[i:i + len(bare)]] == bare]
    return found[0] if len(found) == 1 else -1


def apply(page: str, answer: str) -> str:
    """The page with the answer's pieces put in, "" when there is none or one does not fit."""
    pieces = _PIECE_RE.findall(answer)
    lines = page.split("\n")
    for old, new in pieces:
        wanted = old.rstrip("\n").split("\n")
        at = _spot(lines, wanted)
        if at < 0:
            return ""
        lines[at:at + len(wanted)] = new.rstrip("\n").split("\n") if new.strip() else []
    return "\n".join(lines) if pieces else ""
