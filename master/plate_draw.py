"""A flat plate with holes drawn from its dimensions: "80x50 mm, 6 mm kalınlığında, dört köşesinde 5 mm delik".

The drawing (SVG) and the cutting outline (DXF) come from the numbers the user wrote; anything they did not write
is stated as an assumption.
"""

from __future__ import annotations

import html
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

_SIZE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*[x\u00d7*]\s*(\d+(?:[.,]\d+)?)\s*mm", re.IGNORECASE)
_THICK_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*mm\s*(?:kalınlı|kalinli|thick)|kalınlı[kğ]ı?\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE)
_HOLE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*mm(?:['\u2019]?lik)?\s*(?:çapında\s*|çaplı\s*)?(?:delik|hole)|ø\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE)
_INSET_RE = re.compile(r"kenardan\s*(\d+(?:[.,]\d+)?)\s*mm|(\d+(?:[.,]\d+)?)\s*mm\s*içeride", re.IGNORECASE)
_PLATE_RE = re.compile(r"plaka|levha|flanş|flans|sac|montaj|plate", re.IGNORECASE)


def _number(found: re.Match[str] | None) -> float:
    return float(next(g for g in found.groups() if g).replace(",", ".")) if found else 0.0


def parse(prompt: str) -> dict[str, Any] | None:
    """The plate described, or None when this is not a dimensioned plate."""
    size = _SIZE_RE.search(prompt)
    if not size or not _PLATE_RE.search(prompt):
        return None
    width, height = (float(g.replace(",", ".")) for g in size.groups())
    hole = _number(_HOLE_RE.search(prompt))
    corners = bool(hole) and bool(re.search(r"köşe|kose|corner", prompt, re.IGNORECASE))
    inset = _number(_INSET_RE.search(prompt))
    assumed = []
    if hole and not inset:
        inset = max(hole, 6.0)
        assumed.append(f"delik merkezleri kenardan {inset:g} mm içeride")
    if not (5 <= width <= 3000 and 5 <= height <= 3000) or (hole and (hole >= min(width, height) / 2 or inset * 2 >= min(width, height) or inset <= hole / 2)):
        return None
    if corners:
        holes = [(x, y) for x in (inset, width - inset) for y in (inset, height - inset)]
    else:
        holes = [(width / 2, height / 2)] if hole else []
        if hole:
            assumed.append("delik plakanın ortasında")
    return {"width": width, "height": height, "thickness": _number(_THICK_RE.search(prompt)), "hole": hole, "holes": holes, "inset": inset, "assumed": assumed}


def svg(plate: dict[str, Any]) -> str:
    w, h, d = plate["width"], plate["height"], plate["hole"]
    scale = 560 / max(w, h)
    pad = 70
    total_w, total_h = w * scale + 2 * pad, h * scale + 2 * pad + 30
    at = lambda x, y: (pad + x * scale, pad + (h - y) * scale)  # noqa: E731
    holes = "".join(f'<circle cx="{at(x, y)[0]:.1f}" cy="{at(x, y)[1]:.1f}" r="{d / 2 * scale:.1f}" fill="#fff" stroke="#111" stroke-width="1.5"/>' for x, y in plate["holes"])
    note = f"{w:g} x {h:g} mm" + (f", kalınlık {plate['thickness']:g} mm" if plate["thickness"] else "") + (f", {len(plate['holes'])} x Ø{d:g} mm delik" if d else "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {total_h:.0f}" width="{total_w:.0f}" height="{total_h:.0f}" font-family="sans-serif" font-size="14">'
            f'<rect width="100%" height="100%" fill="#fff"/><rect x="{pad}" y="{pad}" width="{w * scale:.1f}" height="{h * scale:.1f}" fill="#e5e7eb" stroke="#111" stroke-width="2"/>{holes}'
            f'<line x1="{pad}" y1="{pad - 22}" x2="{pad + w * scale:.1f}" y2="{pad - 22}" stroke="#111"/><text x="{pad + w * scale / 2:.1f}" y="{pad - 28}" text-anchor="middle">{w:g}</text>'
            f'<line x1="{pad - 22}" y1="{pad}" x2="{pad - 22}" y2="{pad + h * scale:.1f}" stroke="#111"/><text x="{pad - 30}" y="{pad + h * scale / 2:.1f}" text-anchor="middle" transform="rotate(-90 {pad - 30} {pad + h * scale / 2:.1f})">{h:g}</text>'
            f'<text x="{pad}" y="{total_h - 18:.0f}">{html.escape(note)}</text></svg>')


def dxf(plate: dict[str, Any]) -> str:
    """A minimal R12 DXF in millimetres: the outline and the holes."""
    w, h = plate["width"], plate["height"]
    lines = ["0", "SECTION", "2", "ENTITIES"]
    for (x1, y1), (x2, y2) in (((0, 0), (w, 0)), ((w, 0), (w, h)), ((w, h), (0, h)), ((0, h), (0, 0))):
        lines += ["0", "LINE", "8", "KONTUR", "10", f"{x1:g}", "20", f"{y1:g}", "11", f"{x2:g}", "21", f"{y2:g}"]
    for x, y in plate["holes"]:
        lines += ["0", "CIRCLE", "8", "DELIK", "10", f"{x:g}", "20", f"{y:g}", "40", f"{plate['hole'] / 2:g}"]
    return "\n".join([*lines, "0", "ENDSEC", "0", "EOF"]) + "\n"


async def stream(plate: dict[str, Any]) -> AsyncIterator[Any]:
    import multimodal_studio as mms

    name = f"plate-{uuid.uuid4().hex[:10]}"
    (mms.media_dir() / f"{name}.svg").write_text(svg(plate), encoding="utf-8")
    (mms.media_dir() / f"{name}.dxf").write_text(dxf(plate), encoding="ascii")
    url = f"/api/assistant/media/{name}"
    assumed = f"\n- **Varsayım:** {', '.join(plate['assumed'])}. Farklıysa söyle." if plate["assumed"] else ""
    yield {"type": "artifact", "kind": "image", "format": "svg", "url": f"{url}.svg", "svg_url": f"{url}.svg"}
    yield (f"## Plaka çizimi\n- Ölçü: {plate['width']:g} x {plate['height']:g} mm" + (f", kalınlık {plate['thickness']:g} mm" if plate["thickness"] else "")
           + (f", {len(plate['holes'])} adet Ø{plate['hole']:g} mm delik" if plate["hole"] else "") + assumed
           + f"\n- [Teknik çizim (SVG)]({url}.svg) · [Kesim dosyası (DXF)]({url}.dxf)\n\n![Plaka]({url}.svg)\n")


def fastpath(prompt: str, has_file: bool) -> Any:
    import chat_stream

    plate = None if has_file else parse(prompt)
    return chat_stream.reply(stream(plate), "plaka-cizimi", "gorsel") if plate else None
