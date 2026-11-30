"""The shop's own screens, written by the platform: "Sepete Ekle" fills the cart and the cart becomes an order.

A model writes these as separate pages that do not share anything, so the button does nothing and the cart page shows
every product. The flow is the same in every shop, so it comes from a tested template.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import panel_templates
from prompt_loader import load_prompt

_CART_RE = re.compile(r"sepet|\bcart\b|checkout", re.IGNORECASE)
_PRODUCTS_RE = re.compile(r"ürün|urun|mağaza|magaza|katalog|vitrin|menü|product|shop|store", re.IGNORECASE)
_ORDERS_RE = re.compile(r"sipariş|siparis|\border", re.IGNORECASE)
_ADDS_RE = re.compile(r"sepete ekle|add to cart", re.IGNORECASE)
_PRICE_RE = re.compile(r"fiyat|price|ucret|ücret|tutar", re.IGNORECASE)
_NAME_RE = re.compile(r"^(?:ad|adi|adı|isim|name|title|baslik|başlık)$|urun_?ad|ürün_?ad|product_?name", re.IGNORECASE)


def _catalogue(ws_dir: Path) -> tuple[str, str, str] | None:
    """(list, name field, price field) of what is sold."""
    for name, record in panel_templates.records_of(ws_dir).items():
        if not isinstance(record, dict) or "id" not in record:
            continue
        price = next((k for k, v in record.items() if _PRICE_RE.search(k) and isinstance(v, int | float) and not isinstance(v, bool)), "")
        title = next((k for k, v in record.items() if _NAME_RE.search(k) and isinstance(v, str)), "")
        if price and title:
            return name, title, price
    return None


def view_of(screens: tuple[tuple[str, str], ...], index: int) -> str:
    """"cart", "products" or "" for the screen, in an app that has a cart page."""
    names = [name for name, _ in screens]
    if not any(_CART_RE.search(name) for name in names):
        return ""
    if _CART_RE.search(names[index]):
        return "cart"
    if _ORDERS_RE.search(names[index]):
        return "orders"
    others = [i for i, name in enumerate(names) if not _CART_RE.search(name) and not _ORDERS_RE.search(name)]
    adds = [i for i in others if _ADDS_RE.search(screens[i][1])]  # every page that promises the button gets one that works
    first = next((i for i in others if _PRODUCTS_RE.search(names[i])), None)
    return "products" if index in (adds or [first]) else ""


def built(ws_dir: Path, screens: tuple[tuple[str, str], ...], index: int) -> str:
    """Write the screen when it is part of the cart flow; what to tell the user, or ""."""
    view = view_of(screens, index)
    found = _catalogue(ws_dir) if view else None
    if not found:
        return ""
    title = screens[index][0]
    config = json.dumps({"view": view, "title": title, "list": found[0], "name": found[1], "price": found[2]}, ensure_ascii=False)
    (ws_dir / "js" / f"screen{index}.js").write_text(load_prompt("panel_shop.js.txt").replace("__INDEX__", str(index)).replace("__CONFIG__", config), encoding="utf-8")
    what = {"products": "Sepete Ekle ile ürün seçme", "cart": "sepet, adet değiştirme ve sipariş formu", "orders": "verilen siparişlerin listesi"}[view]
    return f"\"{title}\" sayfasını model yazmadı, platformun sınanmış mağaza ekranı kondu: {what} çalışır. Siparişler yalnız tarayıcıda saklanır."
