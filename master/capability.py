"""What the platform cannot build is said before and after building, never handed over as if it were there.

A request for a real-time chat used to get a one-browser page with invented message counts; an Android app got a web
page; a reminder app had no timer at all. The model cannot be asked to confess this, so fixed code does.
"""

from __future__ import annotations

import re
from pathlib import Path

import android_apk
import chat_app
import game_templates

_THREE_D_RE = re.compile(r"\b3 ?boyutlu\b|\b3[- ]?d\b|üç boyutlu|\bwebgl\b|three\.?js", re.IGNORECASE)
_PRINT_RE = re.compile(r"yazıcı|printer|\bstl\b|\bcad\b|dxf|step|\bçiz", re.IGNORECASE)  # 3D drawings and models are another matter
_REALTIME_RE = re.compile(r"gerçek zamanlı|canlı sohbet|mesajlaş|iki kişi|farklı (?:tarayıcı|cihaz|bilgisayar)\w*(?:\W+\w+){0,3}?\W+(?:mesaj|oyna|bağlan)|çok oyunculu|multiplayer|real[- ]?time chat", re.IGNORECASE)
_MOBILE_RE = re.compile(r"\bandroid\b|\bios\b|\biphone\b|\bapk\b|play ?store|app ?store|mobil uygulama", re.IGNORECASE)
_REMIND_RE = re.compile(r"hatırlat|bildirim|\balarm\b|notification|remind", re.IGNORECASE)
_TIMER_RE = re.compile(r"\bNotification\b|setInterval\s*\(|setTimeout\s*\(")
_CHARGE_RE = re.compile(r"kredi kartı|online ödeme|ödeme al|ödeme yap|sanal pos", re.IGNORECASE)

NO_NETWORK = ("Eksik: kullanıcılar arasında ağ bağlantısı YOK. Kurduğum şey tek tarayıcıda çalışan bir deneme ekranı; iki kişi birbirine mesaj gönderemez ve ekrandaki sayılar örnek veridir.")
NOT_A_PHONE_APP = "Eksik: bu bir Android/iOS uygulaması (APK) değil; telefonda tarayıcıdan açılan bir web sayfası."
NO_REMINDER = "Eksik: hatırlatma ÇALIŞMIYOR: kodda zamanlayıcı ya da bildirim yok."
REMINDER_OPEN_ONLY = "Not: hatırlatmalar yalnız sayfa açıkken çalışır; tarayıcı kapalıyken bildirim gelmez."
NO_CHARGE = "Eksik: gerçek ödeme alınmaz; ödeme ekranı yalnız görünümdür."


def refusal(prompt: str) -> str:
    """The answer for a build that cannot work at all, "" when it can be built."""
    if _THREE_D_RE.search(prompt) and re.search(r"oyun|game|sahne|yarış|simülasyon|gezin", prompt, re.IGNORECASE) and not _PRINT_RE.search(prompt) and not game_templates.wants(prompt):
        return ("**Bu 3 boyutlu oyunu/sahneyi kuramıyorum**, bu yüzden dakikalarca çalışmayacak bir şey üretmedim: yerel model WebGL kodunu güvenilir yazamıyor. Sınanmış tek 3 boyutlu oyunum araba yarışı.\n\n"
                "Yapabildiğim: aynı oyunu **2 boyutlu** (canvas) kurmak. İstersen `aynı oyunu 2 boyutlu yap` diye yaz.")
    return ""


def _one_screen_chess(prompt: str) -> bool:
    """Chess for two at one screen needs no network, unless players on their own devices were asked for."""
    return game_templates.which(prompt) == "chess" and not re.search(r"çok oyunculu|multiplayer|farklı (?:tarayıcı|cihaz|bilgisayar)|online|internetten", prompt, re.IGNORECASE)


def before(prompt: str) -> list[str]:
    """Limits worth knowing before the wait."""
    if re.search(r"\bapi\b|servis|backend|arka uç", prompt, re.IGNORECASE):
        return []
    checks = ((_REALTIME_RE, NO_NETWORK, chat_app.wants(prompt) or _one_screen_chess(prompt)), (_MOBILE_RE, NOT_A_PHONE_APP, android_apk.wanted(prompt)), (_CHARGE_RE, NO_CHARGE, False))
    return [note for rx, note, built in checks if rx.search(prompt) and not built]


def _code(ws_dir: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted(ws_dir.rglob("*"))
                     if p.suffix in (".js", ".html", ".py") and p.name != "ui.js" and not any(part.startswith(".") or part in ("vendor", "node_modules") for part in p.relative_to(ws_dir).parts))


def after(prompt: str, ws_dir: Path) -> list[str]:
    notes = before(prompt)
    if (ws_dir / "js" / "data.js").is_file():
        notes.append("Not: ekranlardaki kayıtlar ve sayılar örnek veridir; yalnız bu tarayıcıda saklanır.")
    code = _code(ws_dir) if _REMIND_RE.search(prompt) else ""
    if code and not (android_apk.wanted(prompt) and "AndroidBridge" in code):  # in the package the reminder arrives with the app closed
        notes.append(REMINDER_OPEN_ONLY if _TIMER_RE.search(code) else NO_REMINDER)
    return notes
