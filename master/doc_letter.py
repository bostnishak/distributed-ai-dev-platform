"""A petition or a formal letter is half a page: one model call, no research and no scoring rounds."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import doc_store

_LETTER_RE = re.compile(r"dilekçe|istifa (?:mektubu|yazısı)|izin (?:talep )?(?:yazısı|formu)|başvuru yazısı|üst yazı|ihtarname", re.IGNORECASE)
_SYSTEM = ("Kısa, resmi bir Türkçe yazı (dilekçe) yaz. Biçim: ilk satır yazının sunulduğu makam, sonra boş satır, gövde paragrafları, sonra saygı cümlesi. "
           "İsim, tarih ve bilgileri yalnız istekten al; istekte olmayan her bilgiyi [köşeli parantezle boşluk] olarak bırak. Makam istekte yoksa ilk satıra yalnız [Makam] yaz, kurum adı uydurma. "
           "Boş satırı gerçekten boş bırak, \"[Boş Satır]\" gibi işaret yazma. Başka açıklama yazma, markdown kullanma.")


def wanted(prompt: str) -> bool:
    return len(prompt) <= 600 and bool(_LETTER_RE.search(prompt))


def spec_of(prompt: str, text: str) -> dict[str, Any]:
    text = re.sub(r"\[\s*boş satır\s*\]", "\n\n", text, flags=re.IGNORECASE)
    paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text.strip().strip("`")) if p.strip()]
    name = re.search(r"\badım\s+([A-ZÇĞİÖŞÜ]\w+(?:\s+[A-ZÇĞİÖŞÜ]\w+)?)", prompt)
    title = "Dilekçe" if "dilekçe" in prompt.lower() else "Resmi yazı"
    blocks = [{"type": "para", "text": p} for p in paragraphs]
    blocks.append({"type": "signature", "parties": [name.group(1) if name else "[Ad Soyad]"]})
    return {"title": title, "subtitle": "", "blocks": blocks}


async def generate(prompt: str, fmt: str, model: str, out_path: Path, fonts: Any) -> dict[str, Any]:
    import gateway

    res = await gateway.default_client.chat([{"role": "system", "content": _SYSTEM}, {"role": "user", "content": prompt}], model=model, profile="factual", num_predict=900, timeout_s=180.0, feature="document_factory", max_retries=1)
    spec = spec_of(prompt, res.content)
    if len(spec["blocks"]) < 2:
        raise RuntimeError("Yazının metni üretilemedi; lütfen tekrar dener misin?")
    if fmt == "pdf":
        import doc_render_pdf

        doc_render_pdf.build(out_path, spec, fonts, 1.0)
    else:
        import doc_render_docx

        doc_render_docx.build(out_path, spec, fonts)
    doc_store.save(out_path.stem, "blocks", spec)
    return {"file_id": out_path.stem, "format": fmt, "title": spec["title"], "summary": spec["blocks"][0]["text"][:240], "sections": [], "table_headers": [], "table_rows": [],
            "model": model, "sources": [], "url": f"/api/assistant/media/{out_path.name}"}
