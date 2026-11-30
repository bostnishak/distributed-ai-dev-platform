"""An entity-relationship diagram of the tables the user named.

The names come from the request, so nothing is misspelled; the common shop relations are known and the rest are asked
of the model, which may only connect the named tables. Every line carries its cardinality.
"""

from __future__ import annotations

import html
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

import json_repair

_ASK_RE = re.compile(r"\bER\b|varlık[- ]ilişki|entity[- ]relationship|veri ?tabanı (?:diyagram|şema)", re.IGNORECASE)
_LIST_RE = re.compile(r"((?:[^\W\d_]{2,}\s*(?:,\s*|\s+ve\s+|\s+and\s+))+[^\W\d_]{2,})\s+(?:tablo|varlık|entit)\w*", re.IGNORECASE)
# (one side, many side) for the relations every shop has; a word is matched by its beginning
_KNOWN = (("kullanıcı", "sipariş"), ("müşteri", "sipariş"), ("sipariş", "ödeme"), ("kategori", "ürün"), ("kullanıcı", "yorum"), ("ürün", "yorum"),
          ("yazar", "kitap"), ("üye", "ödünç"), ("kitap", "ödünç"), ("doktor", "randevu"), ("hasta", "randevu"), ("öğretmen", "ders"))
_MANY = (("sipariş", "ürün"), ("öğrenci", "ders"), ("kitap", "kategori"))


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def tables_of(prompt: str) -> list[str]:
    found = _LIST_RE.search(prompt)
    if not found:
        return []
    names = [n.strip() for n in re.split(r",|\s+ve\s+|\s+and\s+", found.group(1)) if n.strip()]
    return list(dict.fromkeys(n[:1].replace("i", "İ").upper() + n[1:] for n in names))[:10]


def wanted(prompt: str) -> list[str]:
    names = tables_of(prompt) if _ASK_RE.search(prompt) else []
    return names if len(names) >= 2 else []


def _like(name: str, word: str) -> bool:
    return _low(name).startswith(word[:4])


def known_relations(names: list[str]) -> list[tuple[str, str, str]]:
    """(from, to, "1-N" | "N-N") between the named tables that are certain."""
    found = []
    for kind, pairs in (("1-N", _KNOWN), ("N-N", _MANY)):
        for left, right in pairs:
            a = next((n for n in names if _like(n, left)), None)
            b = next((n for n in names if _like(n, right)), None)
            if a and b and a != b and not any({a, b} == {x, y} for x, y, _ in found):
                found.append((a, b, kind))
    return found


async def described(names: list[str], prompt: str, ask: Any) -> tuple[dict[str, list[str]], list[tuple[str, str, str]]]:
    """Fields of each table and the relations, from the model but limited to the named tables."""
    raw = await ask('Yalnız JSON döndür: {"fields": {"TabloAdi": ["id", "alan"]}, "relations": [["birTaraf", "cokTaraf", "1-N veya N-N"]]}. Yalnız verilen tablo adlarını kullan.',
                    f"Tablolar: {', '.join(names)}\nİstek: {prompt}")
    data = json_repair.loads_top(raw) or {}
    by_name = {_low(n): n for n in names}
    fields = {n: ["id"] for n in names}
    for name, listed in (data.get("fields") or {}).items():
        if (table := by_name.get(_low(str(name)))) and isinstance(listed, list):
            fields[table] = list(dict.fromkeys(["id", *(re.sub(r"[^\w]", "_", str(f))[:24] for f in listed[:8])]))
    relations = known_relations(names)
    for item in data.get("relations") or []:
        if isinstance(item, list) and len(item) >= 3:
            a, b = by_name.get(_low(str(item[0]))), by_name.get(_low(str(item[1])))
            if a and b and a != b and str(item[2]) in ("1-N", "N-N", "1-1") and not any({a, b} == {x, y} for x, y, _ in relations):
                relations.append((a, b, str(item[2])))
    return fields, relations


def svg(fields: dict[str, list[str]], relations: list[tuple[str, str, str]]) -> str:
    names = list(fields)
    columns = 2 if len(names) <= 4 else 3
    box_w, gap_x, gap_y = 220, 190, 110
    heights = {n: 34 + 20 * len(fields[n]) for n in names}
    row_h = max(heights.values()) + gap_y
    place = {n: (40 + (i % columns) * (box_w + gap_x), 40 + (i // columns) * row_h) for i, n in enumerate(names)}
    width = 80 + columns * box_w + (columns - 1) * gap_x
    height = 80 + ((len(names) - 1) // columns + 1) * row_h
    lines, labels = [], []
    for number, (a, b, kind) in enumerate(relations):
        (ax, ay), (bx, by) = place[a], place[b]
        x1, y1, x2, y2 = ax + box_w / 2, ay + heights[a] / 2, bx + box_w / 2, by + heights[b] / 2
        lines.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#64748b" stroke-width="1.6"/>')
        at = 0.5 + (0.1 if number % 2 else -0.1)
        mx, my = x1 + (x2 - x1) * at, y1 + (y2 - y1) * at
        labels.append(f'<rect x="{mx - 22}" y="{my - 11}" width="44" height="20" rx="4" fill="#fff" stroke="#64748b"/><text x="{mx}" y="{my + 4}" text-anchor="middle" font-size="12">{kind.replace("-", " : ")}</text>')
    boxes = []
    for name in names:
        x, y = place[name]
        rows = "".join(f'<text x="{x + 12}" y="{y + 48 + 20 * i}" font-size="13">{html.escape(f)}</text>' for i, f in enumerate(fields[name]))
        boxes.append(f'<rect x="{x}" y="{y}" width="{box_w}" height="{heights[name]}" rx="8" fill="#fff" stroke="#334155"/><rect x="{x}" y="{y}" width="{box_w}" height="28" rx="8" fill="#334155"/>'
                     f'<text x="{x + box_w / 2}" y="{y + 19}" text-anchor="middle" fill="#fff" font-size="14" font-weight="700">{html.escape(name)}</text>{rows}')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" font-family="sans-serif"><rect width="100%" height="100%" fill="#f8fafc"/>'
            + "".join(lines + boxes + labels) + "</svg>")


async def stream(prompt: str, names: list[str]) -> AsyncIterator[Any]:
    import multimodal_studio as mms

    async def ask(system: str, user: str) -> str:
        import gateway

        res = await gateway.default_client.chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model=await mms.pick_best_model("general"), profile="factual",
                                                num_predict=700, timeout_s=120.0, feature="multimodal_studio", max_retries=0)
        return res.content

    yield "Tablolar ve ilişkiler çıkarılıyor...\n\n"
    fields, relations = await described(names, prompt, ask)
    name = f"er-{uuid.uuid4().hex[:10]}.svg"
    (mms.media_dir() / name).write_text(svg(fields, relations), encoding="utf-8")
    url = f"/api/assistant/media/{name}"
    listed = "\n".join(f"- {a} → {b}: {kind.replace('-', ' : ')}" for a, b, kind in relations) or "- (tablolar arasında ilişki bulunamadı)"
    many = "\n\n**Not:** N : N ilişki veritabanında bir ara tabloyla kurulur." if any(k == "N-N" for _, _, k in relations) else ""
    yield {"type": "artifact", "kind": "image", "format": "svg", "url": url, "svg_url": url}
    yield f"## ER diyagramı\n{listed}{many}\n\nAlan adları örnektir; kendi alanlarını yazarsan onlarla çizerim.\n\n- [SVG indir]({url})\n\n![ER diyagramı]({url})\n"


def fastpath(prompt: str, has_file: bool) -> Any:
    import chat_stream

    names = [] if has_file else wanted(prompt)
    return chat_stream.reply(stream(prompt, names), "er-diyagrami", "gorsel") if names else None
