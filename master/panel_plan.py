"""A one-line wish ("e-ticaret sitesi istiyorum") becomes a specification: which pages such a product has and what is on them.

The ordinary research step says what the product usually does; the local model turns that and the user's own words into
named screens, written in the same form a detailed request has, so that panel_builder builds them one at a time.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import json_repair
from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
_MAX_WORDS = 90  # a longer request is its own specification
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
# a product that is used page by page
_PRODUCT_RE = re.compile(
    r"web ?sitesi\w*|\bsite(?:si)?\b|\bportal\w*|yönetim paneli|\bdashboard\b|\bplatformu?\b|otomasyonu?\b|\buygulaması\b|\buygulama\b"
    r"|(?:takip|yönetim|randevu|rezervasyon|satış|stok|bilet|sipariş|kayıt) sistemi?\b|için (?:bir )?sistem\b",
)
_WISH_RE = re.compile(r"istiyorum|isterim|istiyoruz|lazım|gerekiyor|\byap\w*|hazırla\w*|oluştur\w*|\bkur\w*|tasarla\w*|geliştir\w*|\bkodla\w*")
# one page, one tool, another kind of program, a question, or a change to something that exists
_OTHER_RE = re.compile(
    r"tek (?:sayfa|dosya|html)|hesap makinesi|yapılacak|\btodo\b|sayaç|kronometre|\boyun\w*|\blanding\b|açılış sayfası|portfolyo|\bcv\b|özgeçmiş"
    r"|kamera|mikrofon|webcam|ses kayd|barkod okut|konum|\bpython\b|\bscript\b|\bbot\b|\bcli\b|\bapi\b|\bexe\b|masaüstü|\.(?:py|js|html|css)\b"
    r"|nedir|nasıl|hakkında|\bödev|sunum|rapor yaz|e-?posta|\bmail\b|düzelt|değiştir|güncelle|\bekle\b|sitem(?:de|e|i)?\b|yapılır mı|mümkün mü|ne kadar",
)
# "15 dk'm var", "20 dakika içinde hazır olsun"; a feature such as "30 dakikalık randevu" is not a deadline
_BUDGET_RE = re.compile(
    r"(\d{1,3}|yarım|bir)\s*(dk|dakika\w*|saat\w*)(?:\s*['\u2019]?\s*[ıiu]?m)?\s+(?:\w+\s+)?"
    r"(?:var\b|vaktim|zamanım|sürem|kaldı|içine sığ|içinde (?:hazır|bitir|bitsin|yap|teslim|olsun))",
)
_DEFAULT_SCREENS = (
    ("Ana Sayfa", "3 gösterge kartı, çizgi grafik ve son kayıtlar tablosu."),
    ("Liste", "12 kayıtlık tablo, arama, yeni kayıt formu ve silme düğmesi."),
    ("Raporlar", "sütun grafik ve halka grafik."),
)


# "5 dakikada bitir", "30 saniyede yap", "yarım saat"
_WITHIN_RE = re.compile(r"(\d{1,3}|yarım|bir)\s*(dk|dakika|saat|saniye|sn)(?:da|de|ta|te|ya|ye)?\s+(?:içinde\s+)?(?:bitir|bitsin|hazır|yap|teslim|olsun|lazım)")
_HALF_HOUR_RE = re.compile(r"\byarım saat(?:im var)?\s*[.!]?$")
_HURRY_RE = re.compile(r"\bacelem var\b|\bacil\b")
_HURRY_SECONDS = 600


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def wants_pages(prompt: str) -> bool:
    """A short request for a site or an app, with the pages left for us to decide."""
    low = _low(prompt.strip())
    words = low.split()
    if not words or len(words) > _MAX_WORDS or _OTHER_RE.search(low) or not _PRODUCT_RE.search(low):
        return False
    # "kuaför randevu sitesi" needs no verb: the product named on its own is the wish
    return bool(_WISH_RE.search(low)) or (1 < len(words) <= 6 and bool(re.search(r"(?:sitesi|uygulaması|sistemi|paneli|portalı)$", low)))


def budget_seconds(prompt: str) -> int:
    """The time the user says they have, 0 when they set none."""
    low = _low(prompt)
    found = _BUDGET_RE.search(low) or _WITHIN_RE.search(low)
    if not found:
        return 30 * 60 if _HALF_HOUR_RE.search(low) else _HURRY_SECONDS if _HURRY_RE.search(low) else 0
    amount, unit = found.group(1), found.group(2)
    size = 3600 if unit.startswith("saat") else 1 if unit.startswith(("saniye", "sn")) else 60
    if amount.isdigit():
        return int(amount) * size
    return {"yarım": size // 2, "bir": size}[amount]


def _clean(text: Any, limit: int) -> str:
    return " ".join(str(text or "").replace(":", " -").split())[:limit]


def _screens(data: dict[str, Any]) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for item in data.get("screens") or []:
        if not isinstance(item, dict):
            continue
        name = re.sub(r"[.,:;\n()]", " ", str(item.get("name") or "")).strip()[:28]
        content = _clean(item.get("content"), 420)
        if name and content and name not in [n for n, _ in found]:
            found.append((" ".join(name.split()), content))
    return found[:5]


def compose(prompt: str, data: dict[str, Any]) -> str:
    """The plan written as a detailed request: title, palette, the user's own words, then the screens."""
    screens = _screens(data)
    if len(screens) < 3:
        _log.warning("sayfa planı çıkarılamadı; genel üç sayfa kullanılıyor")
        screens = list(_DEFAULT_SCREENS)
    title = _clean(re.sub(r"[.\n]", " ", str(data.get("title") or "")), 50) or "Yeni Uygulama"
    colors = [c for c in data.get("colors") or [] if isinstance(c, str) and _COLOR_RE.match(c)]
    palette = f"\nRenk paleti: {', '.join(colors[:5])}." if len(colors) >= 5 and "#" not in prompt else ""
    listed = ", ".join(name for name, _ in screens)
    body = "\n".join(f"{number}. {name}: {content}" for number, (name, content) in enumerate(screens, 1))
    return f"{title} adlı bir web uygulaması oluştur.\nKullanıcının isteği: {' '.join(prompt.split())}{palette}\nEkranlar: {listed}.\n\n{body}"


def is_generic(spec: str) -> bool:
    """The plan is the platform's own fallback, not one made for this request."""
    return all(f"{name}: {content}" in spec for name, content in _DEFAULT_SCREENS)


async def expand(prompt: str, info: dict[str, Any], generate: Any) -> str:
    """`generate(system, user)` is asked for the page plan; a usable specification comes back in every case."""
    research = "\n".join([str(info.get("purpose") or ""), *[f"- {x}" for x in [*info.get("features", []), *info.get("ui", [])]]]).strip()
    ask = f"Kullanıcının isteği: {prompt}\n" + (f"\nBu tür üründe genelde bulunanlar (araştırma):\n{research}\n" if research else "")
    data: dict[str, Any] = {}
    for attempt in range(2):
        data = json_repair.loads_top(await generate(load_prompt("panel_plan.txt"), ask)) or {}
        if len(_screens(data)) >= 3:
            break
        _log.warning("sayfa planı kullanılamadı (deneme %s)", attempt + 1)
    if 0 < budget_seconds(prompt) < 8 * 60:  # very short on time: fewer pages, each of them finished
        data = {**data, "screens": _screens(data)[:3]}
    return compose(prompt, data)
