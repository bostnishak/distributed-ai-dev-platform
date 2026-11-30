"""Chat-reply wording for generated files, in the language the user wrote in."""

from __future__ import annotations

import re

_TR = {
    "pptx_ready": "PowerPoint Sunumu Hazır",
    "theme": "Tema & Arka Plan",
    "transition": "Slayt Geçiş Animasyonu",
    "total": "Toplam",
    "slides": "slayt",
    "download_pptx": "Sunumu İndir (.PPTX)",
    "content": "Araştırılan Slayt İçeriği",
    "slide": "Slayt",
    "callout": "Vurgu Kartı",
    "file_ready": "Dosyası Hazır",
    "download": "Dosya İndirme Bağlantısı",
    "get": "İndir",
    "chart_note": "Grafik istedin ama tabloda grafiğe çevrilecek sayısal veri yok; sayı uydurmamak için grafik eklemedim. Verilerini yazarsan grafikli hazırlarım.",
    "note": "Not",
}
_EN = {
    "pptx_ready": "PowerPoint presentation ready",
    "theme": "Theme & background",
    "transition": "Slide transition",
    "total": "Total",
    "slides": "slides",
    "download_pptx": "Download presentation (.PPTX)",
    "content": "Slide content",
    "slide": "Slide",
    "callout": "Key insight",
    "file_ready": "file ready",
    "download": "Download link",
    "get": "download",
    "chart_note": "You asked for a chart, but the table has no numeric data to plot; I did not add one rather than invent numbers. Send your figures and I will add it.",
    "note": "Note",
}


def labels(prompt: str) -> dict[str, str]:
    """English labels when the request is in English, Turkish otherwise."""
    from document_factory import _detect_requested_language

    return _EN if _detect_requested_language(prompt) == "English" else _TR


_DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def now_context() -> str:
    """System-prompt line with the server's current date and time, so 'what day is it' has a real answer."""
    from datetime import datetime

    now = datetime.now()
    return (
        f"Güncel tarih ve saat (sunucu saati): {now:%d.%m.%Y} {_DAYS[now.weekday()]}, {now:%H:%M}. "
        "Tarih, gün veya saat sorulursa bunu kullan; canlı veri veya internet erişimin olmadığını unutma."
    )


_TARGETS = (("English", r"ingilizce"), ("German", r"almanca"), ("French", r"fransızca"), ("Spanish", r"ispanyolca"), ("Italian", r"italyanca"), ("Arabic", r"arapça"), ("Russian", r"rusça"), ("Turkish", r"türkçe"))


def _translate_to(prompt: str) -> str:
    head = prompt.split(":", 1)[0].replace("İ", "i").lower()
    if not re.search(r"çevir|tercüme|translate", head):
        return ""
    return next((name for name, word in _TARGETS if re.search(rf"{word}(?:'?(?:ye|ya|e|a))\b|(?:to|into)\s+{name.lower()}", head)), "")


def language_note(prompt: str) -> str:
    """English question -> English answer (the system prompt is Turkish, so small models drift into Turkish otherwise)."""
    from orchestrator.classifier import detect_language

    if target := _translate_to(prompt):
        return f"LANGUAGE: the user asks for a translation into {target}. Write only the translation, in {target}; keep idioms by meaning. No Turkish explanation unless asked."
    if re.search(r"\bsadece\s+kod\b|\byalnız(?:ca)?\s+kod\b|\bonly\s+(?:the\s+)?code\b|\bcode\s+only\b", prompt, re.IGNORECASE):
        return "Yalnız tek bir kod bloğu ver: açıklama, örnek kullanım, test ya da çıktı yazma."
    if detect_language(prompt) != "en":
        return ""
    return "LANGUAGE: the user wrote in English. Write the whole answer in English (headings, steps, notes); never reply in Turkish, and do not mention this rule."
