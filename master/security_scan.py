"""Deterministic security scan of generated source: hard-coded secrets and the common unsafe patterns (no model)."""

from __future__ import annotations

import re
from pathlib import Path

import confidential
import secret_rules

_EXTS = (".py", ".js", ".ts", ".html", ".json", ".env", ".yml", ".yaml")
_UNSAFE_RULES = (
    ("eval kullanımı (kod enjeksiyonu riski)", re.compile(r"(?<![\w.])eval\s*\(")),
    ("innerHTML'e değişken yazılıyor (XSS riski)", re.compile(r"\.innerHTML\s*\+?=\s*(?:[A-Za-z_$][\w$.]*\s*(?:\+|;|$)|[^;]*\+\s*[A-Za-z_$])")),
    ("SQL metni birleştiriliyor (SQL enjeksiyonu riski)", re.compile(r"""execute\w*\(\s*(?:f["']|["'][^"']*["']\s*(?:%|\+|\.format))""")),
    ("kabuk komutu metin birleştirilerek kuruluyor (komut enjeksiyonu riski)", re.compile(r"""(?:os\.system|os\.popen)\s*\(\s*(?:f["']|["'][^"']*["']\s*(?:%|\+|\.format))|shell\s*=\s*True""")),
    ("CORS her kaynağa açık", re.compile(r"""allow_origins\s*=\s*\[\s*["']\*["']""")),
)


def _sources(ws_dir: Path):
    for path in ws_dir.rglob("*"):
        parts = path.relative_to(ws_dir).parts
        if path.is_file() and path.suffix in _EXTS and not any(p.startswith(".") or p in ("node_modules", "vendor") for p in parts[:-1]):
            yield path


def scan(ws_dir: Path) -> list[dict[str, object]]:
    """Findings as {file, line, rule, secret}. Secrets are looked for in every file, unsafe patterns in source files."""
    found: list[dict[str, object]] = []
    for name, why in secret_rules.findings(ws_dir):
        rule, _, line = why.partition(" (satır ")
        found.append({"file": name, "line": int(line.rstrip(")") or 0), "rule": rule, "secret": True})
    for path in _sources(ws_dir):
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            found += [{"file": path.relative_to(ws_dir).as_posix(), "line": number, "rule": name, "secret": False} for name, rx in _UNSAFE_RULES if rx.search(line)]
    return found


def report(ws_dir: Path, limit: int = 4) -> str:
    """One warning line for the chat, or an empty string when nothing was found."""
    found = sorted(scan(ws_dir), key=lambda f: not f["secret"])
    listed = "; ".join(f"{f['rule']} ({f['file']}:{f['line']})" for f in found[:limit])
    return f"Güvenlik taraması {len(found)} bulgu: {listed}" if found else ""


def redact(text: str) -> str:
    """The text with anything that looks like a secret removed (used before a run is stored)."""
    return confidential.redact(secret_rules.redact(text))
