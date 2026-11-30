"""Which palette a message asks for; a colour that only names a product ("yeşil çay", "Mor Ahmet") changes nothing."""

from __future__ import annotations

import re

_COLOR_WORDS = {"mavi": "#2563eb", "lacivert": "#1e3a8a", "yeşil": "#16a34a", "kırmızı": "#dc2626", "turuncu": "#ea580c", "mor": "#7c3aed", "pembe": "#db2777",
                "sarı": "#eab308", "turkuaz": "#0d9488", "gri": "#475569", "siyah": "#111827", "bordo": "#9f1239", "kahverengi": "#92400e", "altın": "#ca8a04"}
_DARK = ("#0f172a", "#1e293b")
_LIGHT = ("#f8fafc", "#ffffff")
_PASTEL = ("#fdf8f6", "#ffffff", "#a78bfa", "#fda4af", "#334155")
_VIVID = ("#fffbeb", "#ffffff", "#e11d48", "#7c3aed", "#111827")
# whole words only: "koyuver" is not "koyu", "açıkla" is not "açık", "moral" is not "mor"
_DARK_RE = r"\bkoyu(?:\b|laştır\w*|ca\b)|\bkaranlık|\bdark\b|\bgece\s+(?:modu|teması|görünümü)"
_LIGHT_RE = r"\baçık\s+(?:tema|renk|olsun|yap)|\baydınlık|\bbeyaz(?:\b|a\b)|\blight\b|\bgündüz\s+modu"
_SPEAKS_OF_LOOK_RE = re.compile(r"\brenk(?:\b|ler\w*|i\b|in\w*)|\brengi\w*|\btema\w*|arka ?plan|\b(?:gece|karanlık|koyu|açık|aydınlık|gündüz)\s+mod\w*|\bdark\s+mode\b|\bton(?:u|ları\w*|larda)\b")
_PART = r"(?:buton|düğme|başlık|başlığ|menü|vurgu|tasarım|görünüm|yazılar|zemin)\w*"


def _color(word: str) -> str:
    return rf"\b{word}(?:y?[ae]|y?[ıiuü]|l[ae]r\w*|ims[ıi]|ums[uü]|l[ıiuü]k)?\b"


def _any_colour() -> str:
    return "|".join([_color(w) for w in _COLOR_WORDS] + [_DARK_RE, _LIGHT_RE, r"\b(?:koyu|açık|beyaz)\b"])


def _about_look(low: str, pattern: str) -> bool:
    """The colour word is what is asked for, not part of a name: "mavi olsun", "başlık kırmızı", "mavi buton"."""
    after = rf"^(?:\s*(?:{_any_colour()}|ve|bir|daha|renkli|ağırlıklı))*\s*(?:$|[.,!;]|olsun|olmalı|olur|olursa|yap\w*|çevir\w*|dön\w*|boya\w*|kullan\w*|istiyorum|{_PART})"
    for found in re.finditer(pattern, low):
        before = low[: found.start()]
        if re.match(after, low[found.end() :]) or re.search(rf"(?:{_PART}|\bdaha)\s+$", before):
            return True
    return False


def new_palette(prompt: str, colors: tuple[str, ...]) -> tuple[str, ...] | None:
    """The palette after a request about colours or the theme; None when the message is not about them."""
    low = prompt.replace("I", "ı").replace("İ", "i").lower()
    speaks = bool(_SPEAKS_OF_LOOK_RE.search(low))
    hexes = re.findall(r"#[0-9a-f]{6}", low)
    bg, card, main, accent, extra = colors
    if re.search(r"\bpastel\b", low) and (speaks or _about_look(low, r"\bpastel\b")):
        bg, card, main, accent, extra = _PASTEL
    elif re.search(r"\bcanlı\b", low) and speaks:
        bg, card, main, accent, extra = _VIVID
    elif re.search(_DARK_RE, low) and (speaks or _about_look(low, _DARK_RE)):
        bg, card = _DARK
        extra = "#f8fafc"
    elif re.search(_LIGHT_RE, low) and (speaks or _about_look(low, _LIGHT_RE)):
        bg, card = _LIGHT
        extra = "#0f172a"
    named = hexes or [code for word, code in _COLOR_WORDS.items() if re.search(_color(word), low) and (speaks or _about_look(low, _color(word)))]
    if named:
        main, accent = named[0], named[1] if len(named) > 1 else accent
    changed = (bg, card, main, accent, extra)
    return changed if changed != colors else None
