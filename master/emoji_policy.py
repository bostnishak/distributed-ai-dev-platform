"""Symbols and line icons first, emojis only when the user asks for them.

Emojis make a panel or a report look like a toy. Prompts forbid them, and because a local model does not always obey,
generated files are also cleaned: an emoji with a typographic equivalent becomes that symbol, the rest are removed.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

_log = logging.getLogger(__name__)
_ASKED_RE = re.compile(r"emoj[iı]|emoticon", re.IGNORECASE)
_REFUSED_RE = re.compile(r"emoj[iı]\w*\s+(?:\w+\s+)?(?:kullanma|olmasın|olmasin|istemiyorum|koyma|ekleme)|(?:no|without)\s+emoj", re.IGNORECASE)
_SYMBOLS = {"\u2705": "\u2713", "\u2714": "\u2713", "\u274c": "\u2715", "\u2716": "\u2715", "\u2b50": "\u2605", "\U0001f31f": "\u2605",
            "\u2764": "\u2665", "\u27a1": "\u2192", "\u2b05": "\u2190", "\u2b06": "\u2191", "\u2b07": "\u2193", "\U0001f534": "\u25cf", "\U0001f7e2": "\u25cf"}
# pictographs, flags and the emoji-style characters of the older symbol blocks; plain symbols (arrows, ticks, stars) stay
_EMOJI_RE = re.compile("[\U0001f000-\U0001faff\u231a\u231b\u23e9-\u23ec\u23f0\u23f3\u25fd\u25fe\u2614\u2615\u2648-\u2653\u267f\u2693\u26a1\u26aa\u26ab"
                       "\u26bd\u26be\u26c4\u26c5\u26ce\u26d4\u26ea\u26f2\u26f3\u26f5\u26fa\u26fd\u270a\u270b\u2728\u274e\u2753-\u2755\u2757\u2795-\u2797\u27b0\u27bf"
                       "\u2b55\ufe0f\u200d\u20e3]")
_TEXT_FILES = (".html", ".js", ".css", ".py", ".md", ".json", ".ts", ".tsx", ".jsx")


def wanted(prompt: str) -> bool:
    return bool(_ASKED_RE.search(prompt)) and not _REFUSED_RE.search(prompt)


def clean(text: str) -> str:
    for emoji, symbol in _SYMBOLS.items():
        text = text.replace(emoji, symbol)
    return _EMOJI_RE.sub("", text)


def clean_workspace(ws_dir: Path) -> int:
    """Cleans the generated text files in place (never libraries or history); returns how many changed."""
    changed = 0
    for path in ws_dir.rglob("*"):
        if path.suffix.lower() not in _TEXT_FILES or not path.is_file() or {"vendor", "node_modules", ".history"} & set(path.relative_to(ws_dir).parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
            if (cleaned := clean(text)) != text:
                path.write_text(cleaned, encoding="utf-8", newline="\n")
                changed += 1
        except (OSError, UnicodeDecodeError) as exc:
            _log.warning("emoji temizliği atlandı %s: %s", path.name, exc)
    return changed
