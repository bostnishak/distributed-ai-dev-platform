"""Excel requests: the model designs the workbook (sheets, formulas, chart) for the request; no fixed layout is reused."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import deliverable_score
import doc_store
import json_repair
import xlsx_builder
from prompt_loader import load_prompt

MAX_ATTEMPTS = 3
NO_CONTENT = "Excel dosyasının içeriğini üretemedim (model geçerli bir çalışma kitabı döndürmedi). Boş ya da kalıp bir dosya vermemek için oluşturmadım; lütfen tekrar dener misin? Ne için kullanacağını kısaca yazarsan sonuç daha iyi olur."


_OWN_RE = re.compile(r"bütçe|butce|gider|gelir|harcama|stok takib|not takib|aidat", re.IGNORECASE)
_SAMPLE_RE = re.compile(r"örnek|ornek|alıştırma|temsili|sample|demo", re.IGNORECASE)


def _own_figures_missing(prompt: str) -> bool:
    """The user's own budget or ledger, with no amounts written: any amount in it would be invented."""
    return bool(_OWN_RE.search(prompt)) and not _SAMPLE_RE.search(prompt) and not re.search(r"\d{2,}", prompt)


def _blank(spec: dict[str, Any]) -> None:
    for sheet in spec["sheets"]:
        sheet["rows"] = [[0 if isinstance(cell, int | float) and not isinstance(cell, bool) else cell for cell in row] for row in sheet["rows"]]
    spec["description"] = f"{spec.get('description', '')} Tutarlar 0 bırakıldı: kendi rakamlarını yaz, formüller hesaplar.".strip()


_HOUSE_RE = re.compile(r"(?:ev|aile|aylık|kişisel|öğrenci)\s+(?:\w+\s+)?bütçe|bütçe\s+(?:takip\s+)?tablosu|gelir[ -]gider", re.IGNORECASE)
_INCOME = ("maaş", "ek gelir", "burs", "gelir", "harçlık")
_NOT_ITEM = re.compile(r"toplam|kalan|formül|excel|tablo|olarak", re.IGNORECASE)


def household(prompt: str) -> dict[str, Any]:
    """Income and spending side by side with both totals and what is left; every amount is the user's to write."""
    listed = prompt.split(":", 1)[1] if ":" in prompt else ""
    named = [w.strip(" .").capitalize() for w in re.split(r",|\s+ve\s+", listed) if w.strip(" .") and not _NOT_ITEM.search(w) and len(w.split()) <= 3]
    spending = [n for n in named if n.lower() not in _INCOME] or ["Kira", "Fatura", "Market", "Ulaşım", "Diğer"]
    rows = [["Maaş", 0, 0], ["Ek gelir", 0, 0], *[[name, 0, 0] for name in spending]]
    summary = [{"label": "Toplam Gelir", "function": "SUM", "column": "Gelir (TL)"}, {"label": "Toplam Gider", "function": "SUM", "column": "Gider (TL)"},
               {"label": "Kalan", "formula": "=@Toplam Gelir-@Toplam Gider"}]
    return {"title": "Aylık Bütçe", "description": "Gelirleri Gelir, harcamaları Gider sütununa yaz; toplamlar ve kalan kendiliğinden hesaplanır. Tutarlar 0 bırakıldı.",
            "sheets": [{"name": "Bütçe", "headers": ["Kalem", "Gelir (TL)", "Gider (TL)"], "rows": rows, "summary": summary}]}


async def generate(prompt: str, target_lang: str, model: str, out_path: Path) -> dict[str, Any]:
    """Quality loop: build, score, and when the score is below target retry once with the concrete problems; the best attempt is kept."""
    if _HOUSE_RE.search(prompt) and _own_figures_missing(prompt):
        spec = xlsx_builder.parse_spec(household(prompt), prompt)
        return _built(spec, "platform-sablonu", out_path, 100)
    import gateway

    schema = load_prompt("b3_xlsx_schema.txt").replace("{target_lang}", target_lang).replace("{today}", datetime.now(UTC).strftime("%d.%m.%Y"))
    best: tuple[dict[str, Any], int] | None = None
    extra = ""
    for _ in range(MAX_ATTEMPTS):
        res = await gateway.default_client.chat([{"role": "system", "content": schema}, {"role": "user", "content": prompt + extra}], model=model, profile="factual", num_predict=3500, timeout_s=300.0, feature="document_factory", max_retries=1)
        spec = xlsx_builder.parse_spec(json_repair.loads_top(res.content), prompt)
        if spec is None:
            continue
        score, issues = deliverable_score.score_workbook(spec, prompt)
        if best is None or score > best[1]:
            best = (spec, score)
        if best[1] >= deliverable_score.TARGET:
            break
        extra = deliverable_score.feedback(issues)
    if best is None:
        raise RuntimeError(NO_CONTENT)
    spec = best[0]
    if _own_figures_missing(prompt):
        _blank(spec)
    return _built(spec, model, out_path, best[1])


def _built(spec: dict[str, Any], model: str, out_path: Path, score: int) -> dict[str, Any]:
    xlsx_builder.build_workbook(out_path, spec)
    doc_store.save(out_path.stem, "workbook", spec)
    first = spec["sheets"][0]
    return {
        "file_id": out_path.stem, "format": "xlsx", "title": spec["title"], "summary": spec["description"], "sections": [],
        "table_headers": first["headers"], "table_rows": first["rows"][:12],
        "model": model, "url": f"/api/assistant/media/{out_path.name}", "quality_score": score,
    }
