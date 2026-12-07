"""The questions of the model exam: each one is graded by a program, never by another model.

coding: the answer is run in the isolated container against the tests below (the kind of code the platform's apps need:
Turkish text, records, SQLite CRUD, money, paging, appointments, CSV). reasoning: one exact answer. context: one fact hidden
in a long text. structured_output: JSON that must carry the right keys, types and values.
"""

from __future__ import annotations

import json

from prompt_loader import load_prompt

CODING: list[dict[str, str]] = json.loads(load_prompt("exam_coding.json"))

REASONING: list[dict[str, str]] = [
    {"id": "discount", "ask": "Bir ürün 800 TL. Önce %25 indirim, sonra kalan fiyata %10 zam yapılıyor. Son fiyat kaç TL?", "answer": "660"},
    {"id": "workers", "ask": "3 ajan bir işi 12 saatte bitiriyor. Aynı hızda çalışan 9 ajan aynı işi kaç saatte bitirir?", "answer": "4"},
    {"id": "order", "ask": "Ali, Berk'ten uzun; Can, Ali'den uzun; Deniz, Berk'ten kısa. En kısa kim? Yalnızca adı yaz.", "answer": "deniz"},
    {"id": "dag", "ask": "Görevler: A bağımlılıksız 2 saat, B A'ya bağlı 3 saat, C A'ya bağlı 4 saat, D hem B'ye hem C'ye bağlı 1 saat. Sınırsız ajanla paralel çalışılırsa tüm iş en erken kaç saatte biter?", "answer": "7"},
    {"id": "count", "ask": "1'den 100'e kadar (100 dahil) olan tam sayılardan kaç tanesi 3'e ya da 5'e tam bölünür?", "answer": "47"},
    {"id": "days", "ask": "Bugün çarşamba. 100 gün sonra haftanın hangi günü olur? Yalnızca günün adını yaz.", "answer": "cuma"},
    {"id": "sql", "ask": "Bir tabloda 5 satır var: stok değerleri 4, 0, 7, 0, 9. 'SELECT COUNT(*) FROM t WHERE stok > 0 AND stok < 8' sorgusu kaç döndürür?", "answer": "2"},
    {"id": "bug", "ask": "Python: x = [1, 2, 3]; y = x; y.append(4); print(len(x)) ne yazdırır?", "answer": "4"},
]

STRUCTURED: list[dict] = [
    {"id": "entities", "ask": "Metin: 'Okul kütüphanesi: kitaplar (başlık, yazar, stok) ve üyeler (ad, sınıf) tutulur; üye kitap ödünç alır.' "
     "Şu JSON'u ver: {\"entities\": [{\"name\": string, \"fields\": [string]}]}. Varlık adları tekil ve küçük harf olsun.",
     "check": {"path": "entities", "list_of": ["name", "fields"], "names_contain": ["kitap", "uye"]}},
    {"id": "endpoints", "ask": "Görev takip uygulaması için görev listeleme, ekleme, güncelleme ve silme uçlarını JSON ver: "
     "{\"endpoints\": [{\"method\": \"GET|POST|PUT|DELETE\", \"path\": string}]}. Yollar /api/gorevler ile başlasın, tekil kayıt için /api/gorevler/{id}.",
     "check": {"path": "endpoints", "list_of": ["method", "path"], "methods": ["GET", "POST", "PUT", "DELETE"], "paths_start": "/api/gorevler"}},
    {"id": "record", "ask": "Metinden kaydı çıkar ve yalnız JSON ver: 'Plakası 34 ABC 123 olan araca 15.03.2026 tarihinde 85200 km'de yağ değişimi yapıldı, ücret 1450,75 TL.' "
     "Biçim: {\"plaka\": string, \"tarih\": \"YYYY-MM-DD\", \"km\": integer, \"islem\": string, \"ucret\": number}",
     "check": {"equals": {"plaka": "34 ABC 123", "tarih": "2026-03-15", "km": 85200, "ucret": 1450.75}, "types": {"islem": "str"}}},
    {"id": "questions", "ask": "Belge: 'Kullanıcılar randevu alır.' Bu belgede belirsiz kalan en az 2 noktayı JSON ver: {\"open_questions\": [string]}",
     "check": {"path": "open_questions", "min_items": 2, "item_type": "str"}},
    {"id": "nested", "ask": "Şu siparişi JSON ver: masa 4, 2 adet çay (birim 15 TL), 1 adet tost (birim 60 TL). "
     "Biçim: {\"masa\": integer, \"kalemler\": [{\"urun\": string, \"adet\": integer, \"birim\": number}], \"toplam\": number}",
     "check": {"equals": {"masa": 4, "toplam": 90}, "path": "kalemler", "list_of": ["urun", "adet", "birim"], "min_items": 2}},
]

# context: a fact hidden in a long text of look-alike records; (records before and after the fact, the record asked for)
CONTEXT_SIZES: list[tuple[int, int]] = [(40, 40), (150, 100), (250, 250), (400, 300)]
