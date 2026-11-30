"""What counts as a secret: values in text, files that hold secrets by their nature, and personal numbers.

Used wherever something leaves a project: GitHub, a server, the local network, the preview, a command's output and an
uploaded file's text on its way into the chat.
"""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

HIDDEN = "[GİZLİ]"
_PLACEHOLDER = (r"(?!\s*['\"]?(?:change|your|<|\[|\{|\$|%|example|ornek|örnek|dummy|test|none\b|null\b|true\b|false\b|\*{3}|x{4}|\.\.\.|os\.|process\.|env\b|getenv|config\.|settings\.|"
                r"parola123|tok_|string\b|str\b|text\b|password\b))")
_NAME = r"[\w.-]*(?:password|passwd|parola|sifre|şifre|_pass\b|pwd|secret|token|api[_-]?key|apikey|client[_-]?secret|private[_-]?key)[\w.-]*"

# (name, pattern, group to hide: 0 = the whole match)
VALUE_RULES: tuple[tuple[str, re.Pattern[str], int], ...] = (
    ("özel anahtar", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----|[A-Za-z0-9+/=\s\\n]{16,})?"), 0),
    ("gizli anahtar", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|sk_live_[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|gh[ousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}"
                                r"|xox[abprs]-[A-Za-z0-9-]{10,}|GOCSPX-[A-Za-z0-9_-]{16,})"), 0),
    ("oturum belirteci", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{8,}"), 0),
    ("yetki başlığı", re.compile(r"(?i)\b(?:Bearer|Basic)\s+(" + _PLACEHOLDER + r"[A-Za-z0-9._~+/=-]{20,})"), 1),
    ("bağlantı adresinde parola", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@'\"]+:" + r"(?!\$|%|\{|<|(?:password|pass|parola|sifre)@)([^\s/@'\"]{3,})@"), 1),
    # in source files only a quoted literal counts
    ("koda gömülü parola/anahtar", re.compile(r"(?i)[\"']?\b" + _NAME + r"[\"']?\s*(?:=|:|=>)\s*[\"'](" + _PLACEHOLDER + r"[^\"'\s]{6,})[\"']"), 1),
)
# configuration files and shell output: NAME=value with no quotes
_PLAIN_RULE = ("ayar dosyasında parola/anahtar", re.compile(r"(?im)^\s*(?:export\s+)?" + _NAME + r"\s*[=:]\s*(" + _PLACEHOLDER + r"[^\s\"'#,;(){}]{6,})\s*$"), 1)
_PLAIN_SUFFIXES = {".env", ".properties", ".yml", ".yaml", ".ini", ".cfg", ".conf", ".toml", ".txt", ""}

# files that are secrets whatever is inside them
SECRET_FILES = (".env", ".env.*", "*.env", "id_rsa*", "id_ed25519*", "id_ecdsa*", "*.pem", "*.key", "*.p12", "*.pfx", "*.keystore", "*.jks", "credentials*.json", "client_secret*.json", "secrets.*",
                "*.sqlite", "*.sqlite3", "*.db", ".git-credentials", ".npmrc", ".pypirc", ".netrc", "hosts.yml", "*.kdbx")
_NOT_SECRET_FILES = (".env.example", ".env.sample", ".env.template", "*.pub")

_CARD_RE = re.compile(r"(?<![\w-])(?:\d[ -]?){12,18}\d(?![\w-])")
_ID_RE = re.compile(r"(?<![\w.,-])[1-9]\d{10}(?![\w.,-])")
_DUMP_RE = re.compile(r"(?i)\binsert\s+into\b")
_PEOPLE_RE = re.compile(r"(?i)^[^\n]*\b(?:tc|tckn|kimlik|telefon|phone|e-?mail|e-?posta|iban)\b[^\n]*[,;\t]")
_SKIP_DIRS = {".git", ".history", ".data", ".deps", "node_modules", "vendor", "__pycache__", "data", "bin", "obj"}
_MAX_BYTES = 2_000_000


def secret_file(path: Path) -> str:
    """Why this file must not leave the computer by its name or kind, or ""."""
    name = path.name.lower()
    if any(fnmatch.fnmatch(name, pattern) for pattern in _NOT_SECRET_FILES):
        return ""
    if any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_FILES):
        return "gizli dosya"
    if path.suffix.lower() not in (".sql", ".csv", ".tsv") or not path.is_file():
        return ""
    head = path.read_text(encoding="utf-8", errors="replace")[:20_000]
    if path.suffix.lower() == ".sql":
        return "veri dökümü" if _DUMP_RE.search(head) else ""
    return "kişisel veri listesi" if _PEOPLE_RE.match(head) else ""


def in_text(text: str, suffix: str = ".py") -> list[tuple[str, int]]:
    """(what was found, line number) for every secret value in the text."""
    rules = [*VALUE_RULES, *([_PLAIN_RULE] if suffix in _PLAIN_SUFFIXES else [])]
    return [(name, text.count("\n", 0, match.start()) + 1) for name, pattern, _ in rules for match in pattern.finditer(text)]


def _luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char) * (2 if index % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def _national_id(digits: str) -> bool:
    """The check digits of a Turkish identity number."""
    d = [int(c) for c in digits]
    return (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10 == d[9] and sum(d[:10]) % 10 == d[10]


def redact(text: str) -> str:
    """The text with secret values replaced; the names around them stay readable."""
    for _name, pattern, group in (*VALUE_RULES, _PLAIN_RULE):
        text = pattern.sub(lambda m, g=group: m[0][: m.start(g) - m.start()] + HIDDEN + m[0][m.end(g) - m.start() :], text)
    return text


def redact_personal(text: str) -> str:
    """Secrets, and card and identity numbers: for text shown or handed to the model from a file or a command."""
    text = _CARD_RE.sub(lambda m: "[KART NO]" if 13 <= len(re.sub(r"\D", "", m[0])) <= 19 and _luhn(re.sub(r"\D", "", m[0])) else m[0], redact(text))
    return _ID_RE.sub(lambda m: "[KİMLİK NO]" if _national_id(m[0]) else m[0], text)


def project_files(root: Path):
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink() and not _SKIP_DIRS.intersection(path.relative_to(root).parts[:-1]):
            yield path


def findings(root: Path) -> list[tuple[str, str]]:
    """(file, why) for every file of the project that holds a secret."""
    found = []
    for path in project_files(root):
        name = path.relative_to(root).as_posix()
        if name.startswith(".workspace"):
            continue
        if why := secret_file(path):
            found.append((name, why))
        elif path.stat().st_size <= _MAX_BYTES and (hits := in_text(path.read_text(encoding="utf-8", errors="replace"), path.suffix.lower())):
            found.append((name, f"{hits[0][0]} (satır {hits[0][1]})"))
    return found


def hidden_from_preview(root: Path, target: Path) -> bool:
    """A preview shows the app, not the project's hidden files, notes or secrets."""
    inside = target.resolve().relative_to(root.resolve())
    return any(part.startswith(".") for part in inside.parts) or bool(secret_file(target))
