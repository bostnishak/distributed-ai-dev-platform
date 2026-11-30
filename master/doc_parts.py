"""A stored document as a list of parts (heading + content), whatever shape it was written in."""

from __future__ import annotations

import copy
import re
from typing import Any

_TEXT_KINDS = ("para", "numbered", "bullets")


def split(record: dict[str, Any]) -> list[dict[str, Any]]:
    spec = record["spec"]
    if record["kind"] == "sections":
        return [{"heading": str(s.get("heading") or ""), "content": str(s.get("content") or "")} for s in spec.get("sections") or [] if isinstance(s, dict)]
    parts: list[dict[str, Any]] = []
    for block in spec.get("blocks") or []:
        if block.get("type") == "heading" or not parts:
            parts.append({"heading": block.get("text", "") if block.get("type") == "heading" else "", "head": block if block.get("type") == "heading" else None, "blocks": []})
        if block.get("type") != "heading":
            parts[-1]["blocks"].append(block)
    return parts


def join(record: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    spec = copy.deepcopy(record["spec"])
    if record["kind"] == "sections":
        spec["sections"] = [{"heading": p["heading"], "content": p["content"]} for p in parts]
    else:
        blocks: list[dict[str, Any]] = []
        for part in parts:
            if part.get("head"):
                blocks.append(part["head"])
            blocks += part["blocks"]
        spec["blocks"] = blocks
    return {"kind": record["kind"], "spec": spec}


def text_of(part: dict[str, Any]) -> str:
    if "content" in part:
        return part["content"]
    lines: list[str] = []
    for block in part["blocks"]:
        if block.get("type") == "para":
            lines.append(block["text"])
        elif block.get("type") in _TEXT_KINDS:
            lines += [f"- {item}" for item in block["items"]]
    return "\n\n".join(lines)


def _blocks_of(text: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for chunk in (c.strip() for c in re.split(r"\n\s*\n|\n(?=[-*] )", text) if c.strip()):
        if chunk.startswith(("- ", "* ")):
            if blocks and blocks[-1]["type"] == "bullets":
                blocks[-1]["items"].append(chunk[2:].strip())
            else:
                blocks.append({"type": "bullets", "items": [chunk[2:].strip()], "own_numbers": False})
        else:
            blocks.append({"type": "para", "text": " ".join(chunk.split())})
    return blocks


def set_text(part: dict[str, Any], text: str) -> None:
    """Replace the part's words; its tables and charts stay."""
    if "content" in part:
        part["content"] = text.strip()
        return
    kept = [b for b in part["blocks"] if b.get("type") not in _TEXT_KINDS]
    part["blocks"] = [*_blocks_of(text), *kept]


def new(record: dict[str, Any], heading: str, text: str) -> dict[str, Any]:
    if record["kind"] == "sections":
        return {"heading": heading, "content": text.strip()}
    return {"heading": heading, "head": {"type": "heading", "text": heading, "level": 1}, "blocks": _blocks_of(text)}


def slides_asked(prompt: str, fmt: str) -> int:
    found = re.search(r"(\d{1,2})\s*(?:slayt|slide)", prompt, re.IGNORECASE)
    return int(found.group(1)) if fmt == "pptx" and found and 2 < int(found.group(1)) <= 30 else 0


def slides_note(slides: int) -> str:
    return f"\n\n[Not: Sunum kapak dahil tam {slides} slayt olacak: tam {slides - 1} bölüm yaz ve tabloyu boş bırak.]"


def fit_slides(spec: dict[str, Any], slides: int) -> dict[str, Any]:
    """The cover plus exactly `slides - 1` sections when the text allows: extra ones go, a long one is divided."""
    if not slides:
        return spec
    wanted = slides - 1
    sections = [s for s in spec.get("sections") or [] if isinstance(s, dict)][:wanted]
    while sections and len(sections) < wanted:
        at = max(range(len(sections)), key=lambda i: len(str(sections[i].get("content") or "")))
        sentences = re.split(r"(?<=[.!?])\s+", str(sections[at].get("content") or "").strip())
        if len(sentences) < 2:
            break
        half = len(sentences) // 2
        sections[at : at + 1] = [{**sections[at], "content": " ".join(sentences[:half])}, {"heading": f"{sections[at].get('heading', '')} (devamı)", "content": " ".join(sentences[half:])}]
    return {**spec, "sections": sections, "table_headers": [], "table_rows": []}


def _stems(text: str) -> set[str]:
    return {w[:4] for w in re.findall(r"[^\W\d_]{3,}", text.replace("I", "ı").replace("İ", "i").lower())}


def find(parts: list[dict[str, Any]], prompt: str, *, slides: bool) -> int | None:
    """The part the request points at: by number, by "giriş"/"sonuç"/"özet", or by words of its heading."""
    low = prompt.replace("I", "ı").replace("İ", "i").lower()
    if numbered := re.search(r"(\d{1,2})\s*\.?\s*(?:inci|nci|uncu|üncü)?\s*(slayt|bölüm|madde)", low):
        at = int(numbered.group(1)) - (2 if slides and numbered.group(2) == "slayt" else 1)  # the first slide is the cover
        return at if 0 <= at < len(parts) else None
    for word, fallback in (("giriş", 0), ("sonuç", len(parts) - 1), ("özet", None)):
        if word in low:
            named = next((i for i, p in enumerate(parts) if word[:4] in _stems(p["heading"])), None)
            return named if named is not None else fallback
    wanted = _stems(low) - {"bölü", "slay", "kısa", "ekle", "dosy", "olar", "word"}
    scored = [(len(wanted & _stems(p["heading"])), i) for i, p in enumerate(parts)]
    best = max(scored, default=(0, 0))
    return best[1] if best[0] else None
