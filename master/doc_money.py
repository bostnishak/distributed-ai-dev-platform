"""The sums of an invoice or a quotation are computed here; the model's own totals are thrown away.

A table with a quantity and a unit price column is the list of items. Its line totals, the subtotal, the tax and the
grand total follow from those two columns and the tax rate the user wrote.
"""

from __future__ import annotations

import re
from typing import Any

import doc_tables

_QTY_RE = re.compile(r"adet|miktar|quantity|\bqty\b", re.IGNORECASE)
_UNIT_RE = re.compile(r"birim|unit\s*price", re.IGNORECASE)
_LINE_RE = re.compile(r"toplam|tutar|total|amount", re.IGNORECASE)
_SUM_ROW_RE = re.compile(r"toplam|kdv|vergi|total|tax|vat|genel|ödenecek", re.IGNORECASE)
_RATE_RE = re.compile(r"(?:kdv|vat|tax)\D{0,12}?%\s*(\d{1,2})|%\s*(\d{1,2})\s*(?:kdv|vat|tax)|(?:kdv|vat)\s+(\d{1,2})\b", re.IGNORECASE)
_INCLUDED_RE = re.compile(r"kdv\s*dahil|vergi\s*dahil|vat\s*included", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"\d[\d.,]*\s*(?:tl\b|₺|try\b|lira)", re.IGNORECASE)


def _number(cell: str) -> float | None:
    return doc_tables.parse_number(re.sub(r"\s*(?:tl|₺|try|lira)\.?$", "", cell.strip(), flags=re.IGNORECASE))


def _column(headers: list[str], pattern: re.Pattern[str], skip: tuple[int, ...] = ()) -> int | None:
    return next((i for i, h in enumerate(headers) if i not in skip and pattern.search(h)), None)


def _items(block: dict[str, Any]) -> float | None:
    """Recompute the line totals of an item table and return their sum; None when the block is not one."""
    headers = [str(h) for h in block.get("headers") or []]
    qty = _column(headers, _QTY_RE)
    unit = _column(headers, _UNIT_RE, (qty,))
    if qty is None or unit is None:
        return None
    line = _column(headers, _LINE_RE, (qty, unit))
    rows = [r for r in block["rows"] if len(r) == len(headers) and _number(r[qty]) is not None and _number(r[unit]) is not None]
    if not rows:
        return None
    if line is None:
        line = len(headers)
        block["headers"] = [*headers, "Tutar (TL)"]
        rows = [[*r, ""] for r in rows]
    total = 0.0
    for row in rows:
        amount = _number(row[qty]) * _number(row[unit])  # type: ignore[operator]
        row[line] = doc_tables.fmt(amount, 2)
        total += amount
    block["rows"] = rows  # rows that were totals of their own are gone
    return total


def _summary(subtotal: float, request: str) -> dict[str, Any]:
    found = _RATE_RE.search(request)
    rate = int(next(g for g in found.groups() if g)) if found else 0
    if not rate:
        rows = [["Genel toplam", doc_tables.fmt(subtotal, 2)]]
    else:
        included = bool(_INCLUDED_RE.search(request))
        net = subtotal / (1 + rate / 100) if included else subtotal
        tax = subtotal - net if included else subtotal * rate / 100
        rows = [["Ara toplam (KDV hariç)", doc_tables.fmt(net, 2)], [f"KDV (%{rate})", doc_tables.fmt(tax, 2)], ["Genel toplam", doc_tables.fmt(net + tax, 2)]]
    return {"type": "table", "headers": ["Açıklama", "Tutar (TL)"], "rows": rows, "caption": ""}


def _states_a_sum(block: dict[str, Any]) -> bool:
    """A block that gives totals of its own, to be replaced by the computed ones."""
    if block.get("type") == "table":
        rows = block.get("rows") or []
        return bool(rows) and sum(bool(r and _SUM_ROW_RE.search(str(r[0]))) for r in rows) * 2 >= len(rows)
    text = " ".join([str(block.get("text") or ""), *map(str, block.get("items") or [])])
    return bool(_SUM_ROW_RE.search(text) and _AMOUNT_RE.search(text))


def apply(blocks: list[dict[str, Any]], request: str) -> list[dict[str, Any]]:
    """The blocks of a document that lists items with quantity and unit price, with every total computed."""
    if not re.search(r"fatura|invoice|teklif|proforma|sipariş|makbuz|quotation", request, re.IGNORECASE):
        return blocks
    sums = [(i, total) for i, b in enumerate(blocks) if b.get("type") == "table" and (total := _items(b)) is not None]
    if len(sums) != 1:
        return blocks
    at, subtotal = sums[0]
    before = [b for b in blocks[:at] if not _states_a_sum(b)]
    after = [b for b in blocks[at + 1 :] if not _states_a_sum(b) and b.get("type") != "chart"]
    return [*before, blocks[at], _summary(subtotal, request), *after]
