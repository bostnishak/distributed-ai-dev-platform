"""An upload that holds nothing to work on is answered directly, in words, before any model sees it."""

from __future__ import annotations

import csv
import io
import zipfile

from fastapi import UploadFile

import safe_archive
import upload_guard

_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff")


def _zip(raw: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            files = [i for i in archive.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, OSError):
        return "**Bu ZIP dosyası bozuk**, açılamıyor. Yeniden sıkıştırıp gönder."
    if not files:
        return "**ZIP boş:** içinde hiç dosya yok; inceleyecek bir şey bulamadım."
    try:
        safe_archive.inspect_zip(raw)
    except safe_archive.UnsafeArchive as exc:
        if "sınırını aştı" in str(exc) and len(files) > safe_archive.MAX_FILES:
            return ""  # too many files to read, but they can still be counted
        return f"**Bu ZIP'i açmadım:** {exc}. Güvenlik sınırı nedeniyle hiçbir dosyasını okumadım."
    return ""


def _table(raw: bytes, name: str) -> str:
    text = raw.decode("utf-8-sig", errors="replace")
    rows = [r for r in csv.reader(io.StringIO(text[:200_000]), delimiter="\t" if name.endswith(".tsv") else (";" if text[:2000].count(";") > text[:2000].count(",") else ",")) if any(c.strip() for c in r)]
    if not rows:
        return "**Dosya boş:** analiz edecek veri yok."
    if len(rows) == 1:
        return f"**Dosyada yalnız başlık satırı var** ({', '.join(rows[0][:12])}); altında hiç kayıt yok, bu yüzden analiz edemiyorum."
    return ""


def _document(raw: bytes, name: str) -> str:
    import extract

    try:
        extract.extract_text(name, raw)
    except upload_guard.PARSE_ERRORS as exc:  # a damaged file; the user needs one sentence
        if "bulunamadı" in str(exc):
            return f"**'{name}' içinde okunabilir metin yok** (taranmış görüntü olabilir)."
        return f"**'{name}' okunamadı:** dosya bozuk ya da uzantısı içeriğiyle uyuşmuyor."
    return ""


def _picture(raw: bytes, name: str) -> str:
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(raw)) as picture:
            picture.verify()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        return f"**'{name}' bir resim değil** (ya da bozuk); içeriğini göremiyorum."
    return ""


async def refusal(file: UploadFile | None, prompt: str) -> str:
    """Why nothing can be done with what was sent, or ""."""
    if file is None or not file.filename:
        return "" if prompt.strip() else "Boş bir mesaj geldi; ne yapmamı istediğini yaz."
    import config

    raw = await file.read(config.MAX_UPLOAD_BYTES + 1)
    await file.seek(0)
    name = file.filename.lower()
    if not raw:
        return "**Yüklenen dosya boş** (0 bayt)."
    if len(raw) > config.MAX_UPLOAD_BYTES:
        return ""  # the size limit answers this itself
    if name.endswith(".zip"):
        return _zip(raw)
    if name.endswith((".csv", ".tsv")):
        return _table(raw, name)
    if name.endswith((".pdf", ".docx", ".pptx", ".xlsx")):
        return _document(raw, name)
    if name.endswith(_IMAGE_EXTS):
        return _picture(raw, file.filename)
    return ""
