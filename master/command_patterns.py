"""The words that ask for each project command. How they are said is judged separately (phrasing)."""

from __future__ import annotations

_OBJECT = r"(?:projeyi|uygulamayı|siteyi|servisi|sunucuyu|bunu|oyunu|programı)"
PATTERNS: tuple[tuple[str, str], ...] = (
    ("delete", r"(?:projeyi|uygulamayı|siteyi|her\s?şeyi|tüm\s+dosyaları|projenin\s+hepsini)\s+(?:komple\s+|tamamen\s+)?sil\w*|^\s*(?:bu\s+)?proje(?:yi)?\s+sil"),
    ("files", r"^(?:proje(?:nin)?\s+|klasördeki\s+)?dosyaları(?:nı)?\s+(?:göster|listele)\w*\s*[.!?]?$|^(?:bu\s+)?klasörde\s+ne\s+var|dosya\s+listesi(?:ni)?\s+(?:göster|ver)"),
    ("show", r"^[\w./-]+\.[a-z]{1,5}(?:['\u2019]?\w*)?\s+(?:dosyasını\s+)?(?:göster|aç)\w*\s*[.!?]?$"),
    ("changes", r"\bneler\s+değişti\b|^son\s+değişiklik(?:ler)?(?:i)?(?:\s+göster)?\s*[.!?]?$"),
    ("deploy", r"sunucu(?:ya|ma|muza|na)\s+(?:\S+\s+){0,2}?(?:dağıt|yükle|kur|gönder|deploy)\w*|^\s*deploy\b"),
    ("ci_run", r"(?:pipeline|boru hattı\w*|ci(?:\s*/\s*cd)?)\w*\s+(?:\S+\s+){0,2}?(?:çalıştır|koş|dene)\w*"),
    ("ci_status", r"(?:pipeline|boru hattı\w*|ci(?:\s*/\s*cd)?|actions)\w*\s+(?:durum\w*|sonuc\w*|sonuç\w*|ne oldu|geçti mi)"),
    ("ci_add", r"(?:ci\s*/\s*cd|cicd|\bci\b|pipeline|boru hattı|github actions|docker\s*file|dockerfile|docker dosya\w*|dağıtım)\w*[^.]{0,40}?(?:ekle|kur|yaz|oluştur|hazırla|yönet)\w*"),
    ("smoke", rf"{_OBJECT}\s+(?:\S+\s+){{0,2}}?test\s*et\w*|çalışıyor mu\s+(?:diye\s+)?(?:bak|test|kontrol)\w*|(?:docker\w*\s+(?:ortamında\s+)?)(?:\S+\s+){{0,3}}?(?:çalıştır|test|kontrol)\w*"),
    ("db_status", r"kayıtları\s+göster\w*\s+veri|veri\s?tabanında\s+(?:ne|kaç)\b|tabloları\s+(?:listele|göster)\w*|\bdb\s+durum\w*|(?:veri\s?tabanı\w*|veritabani\w*|database)\s+(?:\S+\s+){0,2}?(?:durum\w*|kontrol|sağlıklı|göster|incele)\w*|veriler\w*\s+(?:sql\w*\s+)?(?:işleniyor|yazılıyor|kaydediliyor)\s*mu"),
    ("sql", r"^\s*sql\s*:\s*\S"),
    ("create_repo", r"(?:github\w*\s+)?(?:depo\w*|repo\w*)\s+(?:aç|oluştur)\w*|herkese açık depo aç"),
    ("guide", r"github\w*\s+.*(?:nasıl|bağla\w*|bağlantı)|(?:nasıl)\s+.*github"),
    ("auto_on", r"otomatik\s+(?:olarak\s+)?(?:github\w*\s+)?(?:gönder|push|at)\w*(?!.*kapat)|otomatik (?:gönderim|push) (?:aç|açık)"),
    ("auto_off", r"otomatik\s+(?:gönderim\w*|push\w*|göndermeyi)\s+(?:kapat|durdur|kapalı)"),
    ("publish", r"\bpushla\w*|^push(?:\s+et)?\s*[.!]?$|\bgithub\s+a\s+(?:at|gönder|yolla|yükle)\w*|github\w*(?:['\u2019]?\w+)?\s+(?:\S+\s+){0,3}?(?:at|gönder|yükle|koy|push\w*|paylaş|yolla)\w*\b|\bgit\s+push\b|commit\s*(?:ve\s+)?push|github deposu\s*:"),
    ("commit", r"^(?:\S+\s+){0,3}?commit\s*(?:at|yap|le|et)\w*|\bcommitle\w*"),
    ("package", r"(?:paket|kütüphane)\s+(?:kur|yükle|ekle)\w*\s*:?\s*[A-Za-z0-9_.\-\[\]]+\s*$"),
    ("database", r"(?:veri\s?tabanı\w*|veritabani\w*|database|sqlite|postgres\w*|mysql|\bsql)\s+(?:\S+\s+){0,2}?(?:ekle|bağla|kur|olsun|kullan|işle|kaydet|sakla|tut)\w*|veriler\s+(?:kalıcı|sunucuda|veritabanında)\s+\w+"),
    ("command", r"^\s*(?:terminal(?:de)?|komut)\s*:\s*\S|^\s*\$\s+\S"),
    ("lan", r"diğer\s+(?:bilgisayar|cihaz)\w*(?:\s+\S+){0,2}?\s+(?:eriş|aç|gir)\w*|telefon\w*[^.?!]{0,40}?(?:link|gör|aç|bak)\w*|ağa\s+aç\w*|ip\s+adres\w*\s*(?:ver|ile|le)\w*|(?:telefon\w*|aynı ağ\w*)\s*(?:dan|daki)?\s+(?:\S+\s+){0,2}?(?:aç|eriş|gir|bak)\w*"),
    ("stop", rf"^(?:durdur|kapat|stop)\s*[.!]?$|{_OBJECT}\s+(?:durdur|kapat)\w*"),
    ("logs", r"\blog(?:lar[ıi]?)?\s+(?:nerede|göster)\w*|\bhata(?:ları|\s+kayıtlar\w*)\s+göster\w*|(?:sunucu\s+)?(?:günlüğ\w*|günlük\w*|logları?|log kayıtlarını)\s+(?:göster|ver|getir)\w*"),
    ("run", rf"^(?:çalıştır|başlat|run|start)(?:\s+the\s+project)?\s*[.!]?$|(?:projeyi|uygulamayı|siteyi)\s+(?:bir\s+)?aç\w*(?:\s+bakayım)?\s*[.!]?$|(?:siteyi|uygulamayı|projeyi)\s+görmek\s+istiyorum|nasıl\s+görünüyor\s+aç|projeyi\s+çalıştır\w*|{_OBJECT}\s+(?:\S+\s+){{0,3}}?(?:çalıştır|ayağa kaldır|başlat|yayına al)\w*|\bayağa kaldır\w*|(?:localhost|local|yerel)\s*\S*\s+(?:\S+\s+){{0,3}}?(?:link|aç|çalıştır|ver)\w*|link\s+ver\w*"),
    ("open_docker", r"docker\w*(?:['\u2019]\w+)?\s+(?:aç|başlat)\w*"),
    ("open_ollama", r"ollama\w*(?:['\u2019]\w+)?\s+(?:aç|başlat)\w*"),
    ("status", r"(?:docker|ollama|sistem|bilgisayar)\w*\s+(?:durumu|açık mı|çalışıyor mu|bağlı mı|hazır mı)"),
)
