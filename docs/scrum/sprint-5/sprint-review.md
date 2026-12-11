# Sprint 5 — Sprint Review

| | |
|---|---|
| Sprint | 5 (3 Aralık – 16 Aralık 2026) |
| Tarih | 16 Aralık 2026 |
| Katılımcılar | İshak Bostan, Zeynep Duru Küçük, Furkan Kaan Özbeyli, Semih Sarıca, Işıl Karademir, Berfin Yiğit |
| Scrum Master | Zeynep Duru Küçük |
| Toplantı yeri | Online (Discord) + Son sunum |


> **Durum notu (11 Aralık 2026, kod denetimi sonrası):** Bu belgenin tarihi 16 Aralık 2026; toplantı ve son demo henüz yapılmadı. Aşağıda *gerçekleşti* gibi duran demo, hoca geri bildirimi, puanlar ve gerçek saatler **taslaktır**; ekip toplantıdan sonra gerçek değerlerle doldurmalıdır (bkz. `docs/scrum/ekip-doldurmali.md`). Test sayıları 11 Aralık'taki gerçek çalıştırmadan alınmıştır.

## Sprint Hedefi Değerlendirmesi

**Hedef:** Platformu uçtan uca sertleştirin ve demo hazır hale getirin — canlı pano, performans ölçümü, model karşılaştırma, güvenlik ve son belgeleme.

**Sonuç (11 Aralık itibarıyla):** PB-50…PB-54 ve PB-56 kodda var ve testleri geçiyor. PB-55 (son demo provası) 14–16 Aralık'ta yapılacak; sonucu ekip yazacak.

## Tamamlanan Backlog Öğeleri

| ID | Öğe | Sorumlu | Durum |
|---|---|---|---|
| PB-50 | Uçtan uca iş akışı sertleştirme | İshak Bostan | [TAMAMLANDI] |
| PB-51 | Pano: genel bakış + canlı olay akışı | Berfin Yiğit | [TAMAMLANDI] |
| PB-52 | Performans ölçümleri | Zeynep Duru Küçük | [TAMAMLANDI] |
| PB-53 | Ajan / model karşılaştırma görünümü | Berfin Yiğit | [TAMAMLANDI] |
| PB-54 | Son belgeleme ve kullanıcı rehberi | Işıl Karademir | [TAMAMLANDI] |
| PB-55 | Son testler ve demo provası | Semih Sarıca | [PLANLANDI — 14 Ara] |
| PB-56 | Güvenlik sertleştirme | Furkan Kaan Özbeyli | [TAMAMLANDI] |

## Planlanan Demo (16 Aralık'ta yapılacak — gerçekleşmedi)

### Demo Senaryosu 1 — Uçtan Uca Tam Akış
1. `uvicorn master.app:app` ve `python start_agents.py` başlatıldı.
2. Pano'da (◈ Pano sekmesi) 6 ajan çevrimiçi, modelleri farklı görüldü.
3. "Kütüphane Yönetim Sistemi" SRS belgesi yüklendi.
4. 15 görev otomatik oluşturuldu; DAG planlayıcı T1–T2'yi hemen, T3–T11'i T2 bittikten sonra açtı.
5. Ajanlar görevleri paralel çalıştırdı; pano canlı güncellendi.
6. ZIP indirildi: `backend/main.py`, `frontend/index.html`, `docs/README.md` ve diğerleri.

### Demo Senaryosu 2 — Hata Kurtarma
- Plan: `uye3` görev ortasında durdurulur; kira süresi (5 dk) dolunca görev başka bir ajana atanır.
- Kodda doğrulanan: başarısız ya da süresi dolan görev başka ajana gider (`tests/test_review_and_retry_flow.py`, `tests/test_tasks_api.py`). Canlı demoda sonuç ekip tarafından yazılacak.

### Demo Senaryosu 3 — Pano ve Performans
- Pano sekmesi: ajan sayıları, proje durumu, son 20 olay.
- Performans: başarılı / başarısız / süren / yeniden denenen görevler ayrı; atamadan sonuca süre ile modelin üretim süresi ayrı; token/sn yalnız Ollama ölçümü, yoksa "ölçülmedi". Sayılar demo günü panodan alınacak (önceki 47 s / 18 s değerleri doğrulanamadı, kaldırıldı).

### Demo Senaryosu 4 — Güvenlik
- Master yalnızca `127.0.0.1:8000`'e bağlandı; dışarıdan erişim denemesi reddedildi.
- Tailscale aracılığıyla diğer bilgisayarlardan `uye2–uye6` ajanları bağlandı.
- `AGENT_TOKEN` olmadan gönderilen heartbeat → 401 Unauthorized.

## Ürün Sahibi / Hoca Geri Bildirimleri

**[EKİP DOLDURACAK]** — 16 Aralık sunumunda hocanın söyledikleri buraya yazılacak. Önceki metin toplantıdan önce yazılmıştı, gerçek geri bildirim değildi; kaldırıldı.

## Metrikler

| Metrik | Değer |
|---|---|
| Planlanan / Tamamlanan öğe | 7 / 6 (PB-55 demo günü) |
| Toplam sprint sayısı | 5 |
| Toplam otomatik test (11 Ara gerçek çalıştırma) | master 1933 test: 1924 geçti, 3 başarısız (OpenCV kurulumu, debugpy, yeni uç nokta bağlantısı — sonuncusu düzeltildi), 6 atlandı; ajan 19/19 geçti |
| Toplam backlog öğesi teslim edildi | 40 (PB-01 → PB-56, PB-14 hariç) |
| End-to-end çalışma sayısı | [EKİP DOLDURACAK — demo günü] |
| Dashboard refresh | 10 s |
| Desteklenen görev tipi | 7 |
| Desteklenen model | 6 |
