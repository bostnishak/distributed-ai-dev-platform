"""Static checks of a generated page: calls, lookups and data attributes the page uses but never defines."""

from __future__ import annotations

import re

_SCRIPT = re.compile(r'(<script'+chr(92)+'b[^>]*>)(.*?)(</script>)', re.DOTALL | re.IGNORECASE)
_CALLED = re.compile(r"(?<![.\w$])([a-z][a-z0-9]*[A-Z][\w$]*)\s*\(")
_BUILT_IN = {"parseInt", "parseFloat", "setTimeout", "setInterval", "clearTimeout", "clearInterval", "encodeURIComponent",
             "decodeURIComponent", "encodeURI", "decodeURI", "isNaN", "isFinite", "requestAnimationFrame", "structuredClone", "queueMicrotask"}


def undefined_calls(html: str) -> list[str]:
    """camelCase functions the page calls but never defines (editNote(...) with no editNote anywhere)."""
    scripts = " ".join(m[2] for m in _SCRIPT.finditer(html)) + " " + " ".join(re.findall(r"""\bon[a-z]+\s*=\s*["']([^"']*)""", html))
    defined = set(re.findall(r"\bfunction\s+([\w$]+)|\b(?:const|let|var)\s+([\w$]+)\s*=|\bwindow\.([\w$]+)\s*=|^\s*(?:async\s+)?([\w$]+)\s*\([^)]*\)\s*\{", scripts, re.MULTILINE))
    names = {name for group in defined for name in group if name}
    return sorted({name for name in _CALLED.findall(scripts) if name not in names and name not in _BUILT_IN})


def wiped_children(html: str) -> list[str]:
    """Ids the script looks up that sit inside an element whose innerHTML the script overwrites: after the first redraw
    they are gone and getElementById returns null ('empty-message inside product-list')."""
    from html.parser import HTMLParser

    variables = dict(re.findall(r"""(?:const|let|var)\s+([\w$]+)\s*=\s*document\.getElementById\(\s*['"]([\w-]+)['"]\s*\)""", html))
    wiped = {variables.get(target, "") for target in re.findall(r"([\w$]+)\.innerHTML\s*=", html)}
    wiped |= set(re.findall(r"""getElementById\(\s*['"]([\w-]+)['"]\s*\)\.innerHTML\s*=""", html))
    wiped.discard("")
    if not wiped:
        return []
    inside: dict[str, set[str]] = {}

    class Tree(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.open: list[tuple[str, str]] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            own = dict(attrs).get("id") or ""
            for _tag, outer in self.open:
                if outer in wiped and own:
                    inside.setdefault(outer, set()).add(own)
            if tag not in ("br", "img", "input", "meta", "link", "hr", "source", "area", "col", "wbr"):
                self.open.append((tag, own))

        def handle_endtag(self, tag: str) -> None:
            for at in range(len(self.open) - 1, -1, -1):
                if self.open[at][0] == tag:
                    del self.open[at:]
                    break

    Tree().feed(re.sub(r"<script\b.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE))
    used = set(re.findall(r"""getElementById\(\s*['"]([\w-]+)['"]""", html))
    return sorted(f"{child} ({outer} içinde)" for outer, children in inside.items() for child in children & used)


def inline_text(html: str) -> bool:
    """A record's text placed inside an inline handler (onclick="edit(${id}, '${title}')") breaks the page's script as soon as the
    text has an apostrophe, a quote or a line break; the handler may only get the id (or read the text from the page)."""
    return bool(re.search(r"""\bon\w+\s*=\s*["'][^"'\n]*\([^"\n]*['"]?\$\{[^}"\n]*\}['"]?\s*,\s*['"]\$\{|\bon\w+\s*=\s*"[^"\n]*'\$\{[^}]*\}'""", html))


def missing_elements(html: str) -> list[str]:
    """Ids the script looks up directly (getElementById('x').value, or a variable made from it and used) that no element of the
    page has: the lookup gives null and the next property access throws. A lookup that is checked (if (x), x?., x &&) is fine."""
    given = set(re.findall(r"""\bid\s*=\s*\\?["']?([\w-]+)""", html)) | set(re.findall(r"""\.id\s*=\s*["']([\w-]+)["']""", html))
    given |= set(re.findall(r"""setAttribute\(\s*["']id["']\s*,\s*["']([\w-]+)["']""", html))
    out = []
    for name, found in re.findall(r"""(?:const|let|var)\s+([\w$]+)\s*=\s*document\.getElementById\(\s*["']([\w-]+)["']\s*\)\s*;""", html):
        used = re.search(rf"""(?<![\w$.]){re.escape(name)}\s*\.\s*\w""", html)
        guarded = re.search(rf"""(?:if\s*\(\s*!?\s*{re.escape(name)}\b|{re.escape(name)}\s*(?:\?\.|&&|\|\|))""", html)
        if found not in given and used and not guarded:
            out.append(found)
    out += [found for found in re.findall(r"""document\.getElementById\(\s*["']([\w-]+)["']\s*\)\s*\.\s*\w""", html) if found not in given]
    for prefix in re.findall(r"""getElementById\(\s*`([\w-]+)\$\{""", html):  # an id made per record: btn-ozet-${id}
        if not re.search(rf"""\bid\s*=\s*\\?["']?{re.escape(prefix)}\$\{{|\.id\s*=\s*`{re.escape(prefix)}\$\{{|setAttribute\(\s*["']id["']\s*,\s*`{re.escape(prefix)}\$\{{""", html):
            out.append(f"{prefix}${{...}}")
    return sorted(set(out))


def unset_data(html: str) -> list[str]:
    """data-* attributes the script looks elements up by ([data-id="3"]) that no element ever gets."""
    looked = set(re.findall(r"""querySelector(?:All)?\(\s*[`'"][^`'"]*\[data-([\w-]+)""", html))
    camel = lambda name: re.sub(r"-(\w)", lambda m: m[1].upper(), name)  # noqa: E731
    return sorted(name for name in looked if not re.search(rf"""(?<!\[)data-{re.escape(name)}\s*=|dataset\.{camel(name)}\s*=|setAttribute\(\s*['"]data-{re.escape(name)}['"]|dataset\[['"]{camel(name)}['"]\]\s*=""", html))
