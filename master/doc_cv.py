"""A CV says only what its owner said: skill levels, degrees and experience the request never mentioned are removed."""

from __future__ import annotations

import re
from typing import Any

_CV_RE = re.compile(r"\bcv\b|özgeçmiş|ozgecmis|\bresume\b|curriculum", re.IGNORECASE)
_LEVEL_HEAD_RE = re.compile(r"seviye|düzey|level|puan|yetkinlik derecesi", re.IGNORECASE)
_LEVEL_WORD_RE = re.compile(r"\s*[\(\-:\u2013]\s*(?:çok\s+)?(?:ileri|orta|temel|başlangıç|uzman|advanced|intermediate|basic|beginner|expert)(?:[\s-]+(?:orta|ileri|temel))?(?:\s*seviyede?|\s*düzeyde?)?\)?", re.IGNORECASE)
# claims about a person's past, and the words of the request that would make each one theirs
_CLAIMS = ((r"mezun|(?:lisans|üniversite)\w*(?:\s+\w+){0,3}\s+(?:tamamla|derece|bitir)|diploma", r"mezun|lisans|üniversite|diploma|bölüm"), (r"\d+\s*(?:\+\s*)?yıl\w*|deneyime\s+sahib|iş\s+tecrübe", r"yıl|deneyim|tecrübe|çalıştı"),
           (r"sertifika", r"sertifika"), (r"staj\s+yaptı|şirketinde|firmasında", r"staj\s+yaptım|çalıştım|şirket|firma"),
           (r"geliştirdi(?:m|ğim)|projeler(?:de|i)\s+(?:yer\s+al|geliştir)", r"proje|geliştirdim"))
BLANK = {"type": "para", "text": "Doldurulacak: eğitim (okul, bölüm, yıl), deneyim ve projeler yalnız senin bildiğin bilgiler olduğu için boş bırakıldı."}


def _honest(text: str, request: str) -> str:
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if not any(re.search(claim, sentence, re.IGNORECASE) and not re.search(basis, request, re.IGNORECASE) for claim, basis in _CLAIMS):
            kept.append(sentence)
    return " ".join(kept).strip()


def _table(block: dict[str, Any]) -> dict[str, Any] | None:
    keep = [i for i, head in enumerate(block.get("headers") or []) if not _LEVEL_HEAD_RE.search(str(head))]
    if len(keep) == len(block.get("headers") or []):
        return block
    if not keep:
        return None
    return {**block, "headers": [block["headers"][i] for i in keep], "rows": [[row[i] for i in keep] for row in block["rows"]]}


def _block(block: dict[str, Any], request: str, levels: bool) -> dict[str, Any] | None:
    plain = (lambda text: text) if levels else (lambda text: _LEVEL_WORD_RE.sub("", text))
    if block.get("type") == "table":
        return block if levels else _table(block)
    if "items" in block:
        items = [left for item in block["items"] if (left := _honest(plain(str(item)), request))]
        return {**block, "items": items} if items else None
    if block.get("type") == "para":
        text = _honest(plain(str(block.get("text") or "")), request)
        return {**block, "text": text} if text else None
    return block


_FEW_WORDS = 45
_NAME_RE = re.compile(r"\b(?:adım|ismim|adı)\s*[:=]?\s*([A-ZÇĞİÖŞÜ][\wçğıöşü]+(?:\s+[A-ZÇĞİÖŞÜ][\wçğıöşü]+){0,2})")
_ROLE_RE = re.compile(r"^(.{3,60}?)\s+(?:için\s+)(?:bir\s+)?(?:cv|özgeçmiş)", re.IGNORECASE)


def _heading(text: str) -> dict[str, Any]:
    return {"type": "heading", "text": text, "level": 1}


def _para(text: str) -> dict[str, Any]:
    return {"type": "para", "text": text}


def _skills(asked: str) -> list[str]:
    found = re.search(r"([^.;:]*?)\s+(?:biliyorum|kullanıyorum|kullanabiliyorum)", asked)
    if not found:
        return []
    parts = re.split(r",|\s+ve\s+", found.group(1))
    return [p.strip() for p in parts if p.strip() and not _NAME_RE.search(p) and len(p.split()) <= 4]


def _laid_out(asked: str) -> list[dict[str, Any]]:
    name, role = _NAME_RE.search(asked), _ROLE_RE.search(asked.strip())
    skills = _skills(asked)
    blocks = [_heading(name.group(1) if name else "[Ad Soyad]"), _para("Telefon: [doldurun]  ·  E-posta: [doldurun]  ·  Şehir: [doldurun]")]
    if role:
        blocks += [_heading("Hedef"), _para(f"{role.group(1).strip()[:1].upper()}{role.group(1).strip()[1:]} için başvuruyorum.")]
    blocks += [_heading("Beceriler"), {"type": "bullets", "items": skills or ["[Bildiğin araç ve diller]"], "own_numbers": False}]
    blocks += [_heading("Eğitim"), _para("[Okul, bölüm, başlangıç ve bitiş yılı]")]
    blocks += [_heading("Projeler ve deneyim"), _para("[Proje ya da iş adı, ne yaptığın, kullandığın teknoloji]")]
    return blocks


def subtitle(text: str, request: str) -> str:
    """No slogan on a CV: "uzman", "deneyimli" and the like were not said."""
    return "" if _CV_RE.search(request.split("ARAŞTIRMA BULGULARI")[0]) else text


def apply(blocks: list[dict[str, Any]], request: str) -> list[dict[str, Any]]:
    asked = request.split("ARAŞTIRMA BULGULARI")[0].split("\n\n[")[0]
    if not _CV_RE.search(asked):
        return blocks
    if len(asked.split()) <= _FEW_WORDS:
        return [*_laid_out(asked), BLANK]
    levels = bool(re.search(r"seviye|düzey|ileri|orta|temel|başlangıç", asked, re.IGNORECASE))
    kept = [left for block in blocks if (left := _block(block, asked, levels))]
    # a heading with nothing under it goes too
    kept = [b for i, b in enumerate(kept) if not (b.get("type") == "heading" and (i + 1 == len(kept) or (kept[i + 1].get("type") == "heading" and kept[i + 1].get("level", 1) <= b.get("level", 1))))]
    return [*kept, BLANK]
