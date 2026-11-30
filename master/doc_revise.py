"""Changes asked for to a document delivered earlier in the conversation.

Only what was named changes: a part is rewritten, added or removed, or the same content is written in another format.
The rest is kept word for word. A request that cannot be placed is answered with the list of parts, never with a new
document on another subject.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import doc_parts
import doc_store

_FORMATS = {"word": "docx", "docx": "docx", "pdf": "pdf", "powerpoint": "pptx", "pptx": "pptx", "sunum": "pptx", "excel": "xlsx", "xlsx": "xlsx", "csv": "csv"}
_CONVERT_RE = re.compile(r"\b(word|docx|pdf|powerpoint|pptx|sunum|excel|xlsx|csv)\b(?:\s+\w+){0,2}?\s*(?:olarak|formatında|biçiminde|['\u2019]?[ae]\s+(?:çevir|dönüştür)|(?:da|de)\s+ver)|\b(?:çevir|dönüştür)\b.*\b(word|pdf|excel|pptx)\b", re.IGNORECASE)
_DELETE_RE = re.compile(r"\bsil\w*|\bçıkar\w*|\bkaldır\w*", re.IGNORECASE)
_ADD_RE = re.compile(r"\bekle\w*", re.IGNORECASE)
_REWRITE_RE = re.compile(r"kısalt|uzat|genişlet|detaylandır|sadeleştir|özetle|tek cümle|yeniden yaz|\bindir\b|düzelt|değiştir|güncelle|olsun|yap\b|daha (?:kısa|uzun|resmi|sade)", re.IGNORECASE)
_THEME_RE = re.compile(r"\b(koyu|karanlık|dark|açık|aydınlık|light)\b(?:\s+\w+){0,2}?\s*(?:renk\w*|tema\w*|yap|olsun)|(?:renk\w*|tema\w*)\s+(koyu|karanlık|açık|aydınlık)", re.IGNORECASE)
_NEW_RE = re.compile(r"\byeni (?:bir )?(?:rapor|sunum|belge|dosya|tablo|cv)|\bbaşka (?:bir )?konu|hakkında\b.*\b(?:hazırla|oluştur|yaz)", re.IGNORECASE)
_PROJECT_RE = re.compile(r"proje|uygulama|site|sayfa ekle|düğme|buton|github|docker|çalıştır", re.IGNORECASE)
_ROW_RE = re.compile(r"([^\W\d_][\w\s]{1,30}?)\s+(?:satırı|kalemi)\s+(?:da\s+|de\s+)?ekle", re.IGNORECASE)
_SYSTEM = ("Bir belgenin yalnız bir bölümünü düzenliyorsun. Verilen bölüm metnini istenen değişikliğe göre yeniden yaz. Yalnız bölümün yeni metnini döndür: başlık, açıklama, JSON ya da kod yazma. "
           "Bilmediğin sayı, tarih, kaynak ya da isim uydurma. Metnin dilini koru.")


def target(prompt: str, history: str) -> tuple[str, str, dict[str, Any]] | None:
    """(file id, format, stored content) when the message asks to change the document just delivered."""
    text = prompt.strip()
    if not text or len(text) > 400 or _NEW_RE.search(text) or _PROJECT_RE.search(text):
        return None
    if not (_CONVERT_RE.search(text) or _DELETE_RE.search(text) or _ADD_RE.search(text) or _REWRITE_RE.search(text) or _THEME_RE.search(text)):
        return None
    if re.search(r"\?\s*$|\bnedir\b|\bneden\b|\bnasıl\b", text) and not re.search(r"m[ıiuü]s[ıiuü]n", text):
        return None
    found = doc_store.last_document(history)
    record = doc_store.load(found[0]) if found else None
    return (found[0], found[1], record) if found and record else None


def fastpath(prompt: str, history: str, has_file: bool) -> Any:
    """The streamed answer for a change to the document just delivered, or None."""
    import chat_stream

    found = None if has_file else target(prompt, history)
    return chat_stream.reply(stream(prompt, found), "belge-duzenleme", "dokuman") if found else None


async def _ask(instruction: str, current: str) -> str:
    import gateway
    import multimodal_studio as mms

    model = await mms.pick_best_model("deep")
    res = await gateway.default_client.chat([{"role": "system", "content": _SYSTEM}, {"role": "user", "content": f"İstek: {instruction}\n\nBölümün şu anki metni:\n{current or '(yeni bölüm, henüz metin yok)'}"}],
                                            model=model, profile="factual", num_predict=1200, timeout_s=180.0, feature="document_factory", max_retries=0)
    return re.sub(r"^```\w*|```$|^#+\s.*$", "", res.content.strip(), flags=re.MULTILINE).strip()


def _heading_wanted(prompt: str) -> str:
    quoted = re.search(r"[\"'\u2018\u201c]([^\"'\u2019\u201d]{3,60})[\"'\u2019\u201d]", prompt)
    if quoted:
        return quoted.group(1)
    found = re.search(r"([^\W\d_]{3,}(?:\s+[^\W\d_]{3,}){0,2}?)\s+(?:bölümü|bölüm|slaytı|slayt|kısmı)?\s*ekle", prompt, re.IGNORECASE)
    words = [w for w in (found.group(1).split() if found else []) if w.lower() not in ("sonuna", "başına", "bir", "yeni", "rapora", "belgeye", "sunuma", "bu")]
    return " ".join(words).capitalize() if words else "Ek bölüm"


async def _add(record: dict[str, Any], parts: list[dict[str, Any]], prompt: str) -> str:
    heading = _heading_wanted(prompt)
    if re.search(r"kaynak[cç]a|referans", prompt, re.IGNORECASE):
        sources = record["spec"].get("sources") or []
        text = "\n".join(f"- {s}" for s in sources) if sources else "[Kaynakları buraya ekleyin. Bu belge yazılırken doğrulanmış bir kaynak kullanılmadı; kaynak uydurmuyorum.]"
        parts.append(doc_parts.new(record, "Kaynakça", text))
        return "Sona \"Kaynakça\" bölümü eklendi" + ("." if sources else " (kaynaklar boş bırakıldı: uydurmadım, senin doldurman gerekiyor).")
    body = await _ask(f"\"{heading}\" başlıklı yeni bölümü yaz. {prompt}\n\nBelgenin konusu: {record['spec'].get('title', '')}", "")
    if not body:
        return ""
    at = 0 if re.search(r"başına", prompt, re.IGNORECASE) else len(parts)
    parts.insert(at, doc_parts.new(record, heading, body))
    return f"\"{heading}\" bölümü eklendi."


async def _rewrite(parts: list[dict[str, Any]], prompt: str, *, slides: bool) -> str:
    at = doc_parts.find(parts, prompt, slides=slides)
    if at is not None:
        text = await _ask(prompt, doc_parts.text_of(parts[at]))
        if not text or text == doc_parts.text_of(parts[at]):
            return ""
        doc_parts.set_text(parts[at], text)
        return f"\"{parts[at]['heading'] or 'ilk bölüm'}\" bölümü isteğine göre değiştirildi."
    if re.search(r"tarih|\d", prompt):  # "tarihleri 10-14 Mart yap": the parts that hold a date
        dated = [p for p in parts if re.search(r"\d{1,2}\s*[-./]\s*\d|\d{1,2}\s+(?:Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)", doc_parts.text_of(p))]
        changed = 0
        for part in dated[:3]:
            text = await _ask(f"{prompt}. Yalnız tarihi değiştir, başka hiçbir sözcüğe dokunma.", doc_parts.text_of(part))
            if text and text != doc_parts.text_of(part):
                doc_parts.set_text(part, text)
                changed += 1
        return "Tarihler değiştirildi; başka yere dokunulmadı." if changed else ""
    return ""


def _delete(parts: list[dict[str, Any]], prompt: str, *, slides: bool) -> str:
    at = doc_parts.find(parts, prompt, slides=slides)
    if at is None or len(parts) < 2:
        return ""
    gone = parts.pop(at)
    return f"\"{gone['heading'] or 'ilk bölüm'}\" {'slaytı' if slides else 'bölümü'} silindi."


def _workbook_row(record: dict[str, Any], prompt: str) -> str:
    found = _ROW_RE.search(prompt)
    if not found:
        return ""
    label = found.group(1).strip().split()[-1].capitalize()
    sheet = record["spec"]["sheets"][0]
    sheet["rows"].append([label, *[0 if any(isinstance(row[i], int | float) for row in sheet["rows"]) else "" for i in range(1, len(sheet["headers"]))]])
    return f"\"{label}\" satırı eklendi; var olan satırlar aynen duruyor. Sayılar 0: kendi değerlerini yaz, toplam formülleri hesaplar."


def render(record: dict[str, Any], fmt: str, out_path: Path) -> None:
    import document_factory as df

    spec = record["spec"]
    if record["kind"] == "workbook":
        import xlsx_builder

        xlsx_builder.build_workbook(out_path, spec)
        return
    if record["kind"] == "blocks" and fmt in ("docx", "pdf"):
        fonts = df._find_unicode_fonts()
        if fmt == "docx":
            import doc_render_docx

            doc_render_docx.build(out_path, spec, fonts)
        else:
            import doc_render_pdf

            doc_render_pdf.build(out_path, spec, fonts, 1.0)
        return
    if record["kind"] == "blocks":
        spec = {"title": spec["title"], "summary": spec.get("subtitle", ""), "sections": [{"heading": p["heading"], "content": doc_parts.text_of(p)} for p in doc_parts.split(record)]}
    if fmt == "pptx":
        import deep_research as dr

        slides = [{"title": s["heading"], "bullets": [b.strip() for b in re.split(r"(?<=\.)\s+|\n+", s["content"]) if b.strip()]} for s in spec.get("sections") or []]
        theme = {"dark": "corporate", "light": "light"}.get(spec.get("theme") or "")
        dr.build_pptx_presentation(title=str(spec.get("title") or ""), subtitle=str(spec.get("summary") or "")[:180], slides=slides, out_path=out_path,
                                   theme=dict(dr.TOPIC_THEMES[theme]) if theme else None)
        return
    content = df._DocContent(str(spec.get("title") or ""), str(spec.get("summary") or ""), list(spec.get("sections") or []), [str(h) for h in spec.get("table_headers") or []], list(spec.get("table_rows") or []), spec.get("lang") or "Türkçe")
    df._compile_deliverable_file(out_path.parent, out_path.stem, fmt, content)


def _convert_to(prompt: str, fmt: str, record: dict[str, Any]) -> tuple[str, str]:
    found = _CONVERT_RE.search(prompt)
    wanted = _FORMATS.get(next((g for g in found.groups() if g), "").lower(), "") if found else ""
    if not wanted or wanted == fmt:
        return fmt, ""
    if (record["kind"] == "workbook") != (wanted == "xlsx") and (record["kind"] == "workbook" or wanted == "xlsx"):
        return fmt, f"Bu belgeyi {wanted} biçimine çeviremiyorum."
    return wanted, f"Aynı içerik {wanted.upper()} olarak da hazırlandı."


async def change(prompt: str, fmt: str, record: dict[str, Any]) -> tuple[str, dict[str, Any], list[str]]:
    """(format, new content, what was done); an empty list means nothing could be changed."""
    done: list[str] = []
    slides = fmt == "pptx"
    if record["kind"] == "workbook":
        if said := _workbook_row(record, prompt):
            done.append(said)
    else:
        parts = doc_parts.split(record)
        if theme := _THEME_RE.search(prompt):
            if slides:
                record["spec"]["theme"] = "dark" if (theme.group(1) or theme.group(2)).lower() in ("koyu", "karanlık", "dark") else "light"
                done.append("Slayt renkleri değiştirildi.")
            else:
                done.append("Renk teması yalnız sunumlarda değiştirilebiliyor; bu belgede renklere dokunmadım.")
        rest = _THEME_RE.sub(" ", prompt)
        if _DELETE_RE.search(rest):
            if said := _delete(parts, rest, slides=slides):
                done.append(said)
        elif _ADD_RE.search(rest):
            if said := await _add(record, parts, rest):
                done.append(said)
        elif _REWRITE_RE.search(_CONVERT_RE.sub(" ", rest)) and (said := await _rewrite(parts, _CONVERT_RE.sub(" ", rest), slides=slides)):
            done.append(said)
        record = doc_parts.join(record, parts)
    fmt, said = _convert_to(prompt, fmt, record)
    return fmt, record, [*done, said] if said else done


def _unplaced(record: dict[str, Any]) -> str:
    heads = [p["heading"] for p in doc_parts.split(record)] if record["kind"] != "workbook" else record["spec"]["sheets"][0]["headers"]
    listed = "\n".join(f"{i}. {h or '(başlıksız giriş)'}" for i, h in enumerate(heads, 1))
    return (f"**Belgede hiçbir şeyi değiştirmedim:** isteğinin hangi bölüme ait olduğunu anlayamadım. Belgenin bölümleri:\n{listed}\n\n"
            "Bölümün adını ya da numarasını söyleyerek tekrar yaz (ör. `2. bölümü kısalt`, `kaynakça ekle`, `word olarak ver`).")


async def stream(prompt: str, found: tuple[str, str, dict[str, Any]]) -> AsyncIterator[Any]:
    import multimodal_studio as mms

    _, fmt, record = found
    yield "Belgenin yalnız söylediğin yeri değiştiriliyor...\n\n"
    new_fmt, changed, done = await change(prompt, fmt, record)
    if not done:
        yield _unplaced(record)
        return
    file_id = f"doc-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    out_path = mms.media_dir() / f"{file_id}.{new_fmt}"
    await asyncio.to_thread(render, changed, new_fmt, out_path)
    doc_store.save(file_id, changed["kind"], changed["spec"])
    url = f"/api/assistant/media/{out_path.name}"
    yield {"type": "artifact", "kind": "document", "format": new_fmt, "url": url}
    listed = "\n".join(f"- {line}" for line in done)
    yield f"## Belge güncellendi\n{listed}\n- **İndir:** [{changed['spec'].get('title') or 'belge'} (.{new_fmt})]({url})\n\nSöylemediğin bölümlere dokunulmadı.\n"
