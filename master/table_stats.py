"""Exact figures for uploaded tables, computed in code, so the model quotes them instead of doing arithmetic itself.

Besides column totals this reports data-quality problems row by row (blank, non-numeric, negative values) and group totals
(e.g. revenue per seller) computed only from the valid rows, so the answer can say exactly which rows were left out.
"""

from __future__ import annotations

import re

from document_chart import to_number
from document_formulas import _PRICE_RE, _QTY_RE, _col

_MAX_ROWS = 1_000_000
_TOTAL_RE = re.compile(r"^\s*(?:genel\s+|ara\s+)?(?:toplam|total|subtotal|grand total|yekün|yekun)\b", re.IGNORECASE)  # a row that already adds the others up


def _parse(text: str, minimum: int = 2) -> tuple[list[str], list[list[str]], list[str]] | None:
    """(headers, data rows, notes about rows left out). A total row or an empty row is not a record."""
    table = text.split("\n### ", 1)[0]  # a profile appended after the table is not part of it
    lines = [ln for ln in table.splitlines() if " | " in ln or ln.endswith(" |")]
    if len(lines) < minimum + 1:
        return None
    rows = [[c.strip() for c in f"{ln} ".split(" | ")] for ln in lines[: _MAX_ROWS + 1]]
    width = len(rows[0])
    body = [r for r in rows[1:] if len(r) == width and any(r)]
    totals = [r for r in body if _TOTAL_RE.match(next((c for c in r if c), ""))]
    body = [r for r in body if r not in totals]
    left = [f"\"{next(c for c in r if c)}\" satırı bir toplam satırı; kayıt sayılmadı" for r in totals[:3]]
    if len(lines) > _MAX_ROWS + 1:
        left.append(f"yalnız ilk {_MAX_ROWS} satır hesaplandı, dosya daha uzun")
    return (rows[0], body, left) if width >= 2 and len(body) >= minimum else None


def _fmt(x: float) -> str:
    """Turkish notation (3.104 and 2.345,5): the model copies the figure as it reads it."""
    text = f"{x:,.2f}".rstrip("0").rstrip(".")
    return text.translate(str.maketrans(",.", ".,"))


def _numeric_columns(headers: list[str], rows: list[list[str]]) -> dict[int, list[float | None]]:
    """Columns where most cells are numbers; bad cells stay None so they can be reported."""
    cols: dict[int, list[float | None]] = {}
    for ci in range(len(headers)):
        vals = [to_number(r[ci]) for r in rows]
        if sum(v is not None for v in vals) >= max(min(2, len(rows)), int(0.5 * len(rows))):
            cols[ci] = vals
    return cols


def _who(row: list[str]) -> str:
    """The first two text cells identify a row for the user (e.g. seller and product)."""
    return " / ".join(c for c in row[:2] if c and to_number(c) is None) or "satır"


def _problems(headers: list[str], rows: list[list[str]], numeric: dict[int, list[float | None]]) -> tuple[list[str], set[int]]:
    notes, bad_rows = [], set()
    for ci, vals in numeric.items():
        for ri, v in enumerate(vals):
            cell = rows[ri][ci]
            if v is None:
                notes.append(f"satır {ri + 2} ({_who(rows[ri])}): '{headers[ci]}' {'boş' if not cell else f'sayı değil ({cell})'}")
                bad_rows.add(ri)
            elif v < 0:
                notes.append(f"satır {ri + 2} ({_who(rows[ri])}): '{headers[ci]}' negatif ({cell})")
                bad_rows.add(ri)
    return notes, bad_rows


def _group_totals(headers: list[str], rows: list[list[str]], values: list[float | None], label: str) -> list[str]:
    out: list[str] = []
    for ci, h in enumerate(headers):
        names = [r[ci] for r in rows]
        distinct = set(names)
        if any(to_number(n) is not None or n.startswith("=") for n in names) or not 2 <= len(distinct) <= max(2, len(rows) // 2) or len(distinct) > 15:
            continue
        sums = {k: sum(v for r, v in zip(rows, values, strict=True) if r[ci] == k and v is not None) for k in distinct}
        ranked = sorted(sums.items(), key=lambda kv: -kv[1])
        out.append(f"- {h} bazında {label}: " + "; ".join(f"{k}: {_fmt(v)}" for k, v in ranked) + f"  (en yüksek: {ranked[0][0]})")
    return out


def summary(extracted_text: str) -> str:
    """A 'computed summary' block for a table-like text (each sheet of a workbook on its own), or ''."""
    sheets = re.split(r"^--- Sayfa: (.+?) ---$", extracted_text, flags=re.MULTILINE)
    if len(sheets) < 5:
        return _one(extracted_text)
    blocks, totals, products = [], {}, []
    for name, body in zip(sheets[1::2], sheets[2::2], strict=True):
        if said := _one(body, 1):  # a sheet with a single row still counts
            blocks.append(f"\n[Sayfa: {name}]{said}")
        parsed = _parse(body, 1)
        if not parsed:
            continue
        headers, rows, _ = parsed
        numeric = _numeric_columns(headers, rows)
        for ci, values in numeric.items():
            found = totals.setdefault(headers[ci], [0.0, 0])
            found[0] += sum(v for v in values if v is not None and v >= 0)
            found[1] += 1
        if (value := _product(headers, numeric)) is not None:
            products.append((name, value))
    shared = [f"- {head}: bütün sayfaların toplamı {_fmt(total)}" for head, (total, count) in totals.items() if count > 1 and not _PRICE_RE.search(head)]  # unit prices do not add up
    if len(products) > 1:
        shared.append(f"- Ciro (adet x fiyat): {'; '.join(f'{n}: {_fmt(v)}' for n, v in products)}; BÜTÜN SAYFALAR TOPLAMI {_fmt(sum(v for _, v in products))}")
    return "".join(blocks) + ("\n\n--- Koddan HESAPLANMIŞ sayfalar arası toplam ---\n" + "\n".join(shared) if shared else "")


def _product(headers: list[str], numeric: dict[int, list[float | None]]) -> float | None:
    """Quantity times unit price over the rows where both are sound, when the sheet has such columns."""
    qty = _col(headers, _QTY_RE, set())
    price = _col(headers, _PRICE_RE, {qty} if qty is not None else set())
    if qty not in numeric or price not in numeric:
        return None
    return sum(q * p for q, p in zip(numeric[qty], numeric[price], strict=True) if q is not None and p is not None and q >= 0 and p >= 0)


def _one(extracted_text: str, minimum: int = 2) -> str:
    parsed = _parse(extracted_text, minimum)
    if parsed is None:
        return ""
    headers, rows, left = parsed
    numeric = _numeric_columns(headers, rows)
    problems, bad = _problems(headers, rows, numeric)
    out: list[str] = []
    for ci, vals in numeric.items():
        good = [v for r, v in zip(rows, vals, strict=True) if v is not None and v >= 0]
        if good:
            out.append(f"- {headers[ci]} (geçerli {len(good)} satır): toplam {_fmt(sum(good))}, ortalama {_fmt(sum(good) / len(good))}, en küçük {_fmt(min(good))}, en büyük {_fmt(max(good))}")
    qty = _col(headers, _QTY_RE, set())
    price = _col(headers, _PRICE_RE, {qty} if qty is not None else set())
    metric: list[float | None] | None = None
    label = ""
    if qty in numeric and price in numeric:
        metric = [None if i in bad else numeric[qty][i] * numeric[price][i] for i in range(len(rows))]  # type: ignore[operator]
        label = f"{headers[qty]} x {headers[price]}"
        valid = [m for m in metric if m is not None]
        out.append(f"- {label} (yalnızca sorunsuz satırlar çarpılıp toplanır): toplam {_fmt(sum(valid))} ({len(valid)} satır)")
    elif numeric:
        metric = [None if i in bad else v for i, v in enumerate(numeric[max(numeric)])]
        label = headers[max(numeric)]
    if metric:
        out += _group_totals(headers, rows, metric, label)
    out += [f"- {note}." for note in left]
    if problems:
        out.append(f"- VERİ SORUNLARI ({len(problems)}): " + "; ".join(problems[:20]) + " → bu satırlar yukarıdaki çarpım/grup toplamlarına dahil EDİLMEDİ.")
    if not out:
        return ""
    return f"\n\n--- Koddan HESAPLANMIŞ tablo özeti ({len(rows)} satır; bu rakamları aynen kullan, kendin hesaplama, veri sorunlarını kullanıcıya açıkça söyle) ---\n" + "\n".join(out)


def looks_tabular(text: str) -> bool:
    return bool(re.search(r" \| ", text))
