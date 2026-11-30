"""What is wanted of an existing app without a change verb: "yazılar çok küçük", "menü sola kaysın", "fiyatlar yanlış hesaplanıyor"."""

from __future__ import annotations

import re

_RE = re.compile(
    r"\b(?:kaysın|dursun|sorsun|açılsın|kapansın|görünsün|gözüksün|çıksın|göstersin|kaydetsin|uyarsın|yüklensin|sıralansın|hesaplasın|hesaplansın|ortalansın|büyüsün|küçülsün)\b"
    r"|\bortala(?:\b|yın\b|r\s+mısın)|\bhizala\w*|\b(?:sağa|sola|yukarı|aşağı|üste|alta)\s+(?:al|taşı|kaydır|yasla)\w*"
    r"|\b(?:çok|fazla)\s+(?:küçük|büyük|koyu|soluk|sıkışık|dar|geniş|yavaş)\b|\bdaha\s+hızlı\b|\bokunmuyor\b"
    r"|\byanlış\s+\w+(?:yor|mış|miş)\b|\b(?:hesaplan|hesapla|kaydet|kaydedil|açıl|yüklen|güncellen|silin|eklen|listelen)m[ıiuü]yor\b",
)


def wants_change(prompt: str) -> bool:
    return bool(_RE.search(prompt.replace("I", "ı").replace("İ", "i").lower()))
