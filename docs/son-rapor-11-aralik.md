# Son rapor: denetim düzeltmeleri ve hoca belgesiyle canlı deneme (11 Aralık 2026)

Dal: `ishak/denetim-duzeltmeleri`. PR #42 açık, merge edilmedi.

## 1. Doğrulanan sorunlar ve düzeltmeler

**Arkadaşların 8 bulgusu** (hepsi koddan doğrulandı ve düzeltildi):
1. Başarısız görev "done" sayılıyordu. Artık `failed` olarak kaydediliyor ve başka bir ajana yeniden atanıyor (en fazla 3 deneme).
2. Doğrulama görev tipine bakmıyordu. Artık tipe göre denetleniyor: arka uç kod, test `def test_`, arayüz HTML, veritabanı `CREATE TABLE` içermeli.
3. İnceleme görevine gerçek kod gitmiyordu ve inceleme yazarın kendisine düşebiliyordu. İkisi de düzeltildi. KRİTİK bulgular düzeltme görevine dönüşüyor (en fazla 2 tur).
4. Ajan seçimi modelin bağlam kapasitesine bakmıyordu. Artık görevi sığdıramayan model seçilmiyor; seçim gerekçesi puanı, bağlamı ve yükü gösteriyor.
5. Performans ölçümü gerçek değildi. Artık başarılı, başarısız, süren ve yeniden denenen görevler ayrı sayılıyor. Hız yalnızca Ollama ölçümü varsa gösteriliyor, yoksa "ölçülmedi" yazıyor.
6. Ajanların testleri çalıştırılmıyordu. Artık Docker kutusunda çalışıyor, sonuç `project_checks` tablosuna kaydediliyor ve en fazla 2 düzeltme turu yapılıyor.
7. PB-60/61 (varlık ve açık soru çıkarımı) model yanıtından sonra belgeye karşı denetleniyor.
8. Belgeler kodla eşitlendi; olmamış toplantı/demo "yapıldı" yazıları düzeltildi.

**Işıl'ın 6 bulgusu:**
1. PB-32: her projenin git deposu var ve her kabul edilen sonuç, yazan ajanın adıyla commit ediliyor.
2. İnceleme görevleri artık `code_review` ağırlıklarını kullanıyor.
3. Görevi yalnızca atanan ajan iptal edebiliyor.
4. Süresi dolan kira bir deneme sayılıyor ve sessiz kalan ajan dışlanıyor.
5. SRS ve mimari belgeleri kodla eşitlendi.
6. Model karşılaştırması gerçek görev sonuçlarından hesaplanıyor.

**Hoca PDF'iyle canlı çalışmada bulunup platformda düzeltilen hatalar:**
- **Uç noktaların yolları:** `/api/booklar` gibi Türkçe çoğullar ve belgenin kapsam dışı saydığı CRUD uçları ekleniyordu. Artık belgedeki uç noktalar sözleşme sayılıyor ve ajanların arka ucu genel CRUD yedeğiyle değiştirilmiyor.
- **Dil seçimi:** "Node, Python veya Java" yazan belgede Java seçiliyordu; artık Python seçiliyor.
- **İnceleme düzeltmeleri:** asıl dosyanın yerine geçmiyordu; artık geçiyor.
- **Sunucunun doldurduğu alanlar:** denetim `id`/`created_at` alanlarını istemciden gönderiyordu; artık göndermiyor.
- **Veri kaybı:** SQLite dosyası geçici klasöre yazılıyordu; artık `DATA_DIR` altında, veri yeniden başlatmada kalıyor ve ZIP'e giriyor.
- **İş dağılımı:** boştaki ajanlar görev alamıyordu; yük cezası ve nötr puan düzeltmesiyle çözüldü.
- **Geç gelen sonuç:** artık işi yapan ajanın adıyla kaydediliyor.
- **Düzeltme görevlerinin dallanması:** bir incelemenin bulguları tek düzeltme görevinde toplanıyor; önceden iki turda 9 düzeltme ve 9 inceleme oluşuyordu.
- **Belgenin okunması:** entegrasyon ajanı belgenin yalnızca ilk 3000 karakterini görüyordu; artık tamamını görüyor (en fazla 10000 karakter, API bölümü korunarak).
- **Kurulum hata mesajı:** hatanın nedeni görünmüyordu; artık traceback'in sonu gösteriliyor.
- **Eski veritabanı:** yeni kodu bozuyordu. Artık `.data/onceki/` klasörüne taşınıyor (silinmiyor) ve ZIP'e girmiyor.
- **Pydantic sürüm uyumsuzluğu:** ajanların Pydantic 1 yazımı her istekte 500 veriyordu; platform artık bunu düzeltiyor.
- **Uydurma örnek kayıtlar:** boş veritabanına uydurma kayıt ekleyen blok kapatılıyor.
- **Liste/sözlük uyumsuzluğu:** liste döneceği bildirilip sözlük döndüren uç 500 veriyordu; artık vermiyor.
- **Revize:** 7B modelde kalıyor; daha fazla ucu bozan bir değişiklik geri alınıyor. Revize sonrası not artık "istek uygulandı" diye doğrulanmamış bir iddiada bulunmuyor.

## 2. Değişen dosyalar
Toplam 42 dosya, +2067/−257 satır (`origin/main..HEAD`).
- **Platform:** `master/tasks_api.py`, `db_tasks.py`, `db.py`, `selection.py`, `validation.py`, `review_scheduler.py`, `task_weights.py`, `decompose.py`, `doc_checks.py`, `project_web.py`, `project_live.py`, `project_integrate.py`, `project_langs.py`, `project_repo.py`, `project_tests.py`, `crud_page.py`, `output_api.py`, `perf_api.py`, `service_run.py`, `local_standin.py`, `distributed/api.py`. Yeni migration: `0020_task_outcomes_and_project_checks.sql`.
- **Arayüz:** `master/static/js/agents.js`, `dashboard.js`, `project_app.js`, `api_types.js`.
- **Testler:** `test_doc_checks.py`, `test_project_web.py`, `test_review_and_retry_flow.py`, `test_project_tests.py`, `test_tasks_api.py`.
- **Belgeler:** `docs/architecture.md`, `docs/scrum/sprint-5/*`, `docs/scrum/ekip-doldurmali.md`, rapor (`.docx`/`.pdf`).

## 3. Çalıştırılan testler ve gerçek sonuçlar
- **Master tam takımı** (11 Aralık, 49 dk): 1880 geçti, 5 atlandı, 0 başarısız. Ortama bağlı iki dosya (OpenCV, debugpy, Python 3.15) çalıştırılmadı.
- **Ajan testleri:** 19/19 geçti.
- **Canlı deneme** (proje 69, gerçek Ollama modelleri, tek makine):
  - Belgenin 3 uç noktası ve 2 sayfası doğru çıkarıldı.
  - Görevler 4 ajan/modele dağıldı. Reddedilen bir çıktı başka ajana geçti ve orada tamamlandı.
  - Kalan sonuç: proje 69 (hoca PDF), 7B ile 3 küçük revizeden sonra: POST boş/uzun başlık 400, tekrar 409, belgedeki mesajlarla birebir; arama büyük/küçük harf duyarsız süzüyor, boş arama hepsini veriyor; hiçbir uç 500 vermiyor; sayfalar açılıyor. ZIP ayrı Docker kutusunda çalıştı: 4 eski kayıt geldi, yeni kayıt data/app.db'ye yazıldı. Kalan sapmalar: /recent 3 kitap ama alfabetik sırada; yanıtlar {count, books} yerine düz liste; 201'de created_at yok. 7B büyük revizeyi tek seferde uygulayamadı; bir revizede 500 çıktı ve platform değişikliği otomatik geri aldı.
- **Önemli not:** tek makinedeki yerel yedek ajanlarla (stand-in) yapılan deneme, çok makineli dağıtık çalışmanın kanıtı değildir.

## 4. Canlıda hâlâ doğrulanması gerekenler
- **Tailscale:** bu bilgisayarda bağlanamıyor ("Unable to connect to coordination server"). Kullanıcının yeniden bağlayıp başka bir makineden açması gerekiyor.
- **Çok makineli dağıtım:** arkadaşların makinelerindeki ajanlarla test edilmedi.
- **PB-60 (belirsizlik soruları):** canlı kanıtı zayıf, doğrulanamadı.
- **7B revize sınırı:** model belgenin bütün API kurallarını tek istekte uygulayamıyor; istek fonksiyon fonksiyon küçük parçalara bölünmeli.
- **Görev devri** (ajan görev ortasında durunca görevin başka ajana geçmesi): CANLI DOĞRULANDI (17:46–17:55, ikinci master 8010, STANDIN=off): canli-a (qwen2.5-coder:7b) T2'yi aldı, görev ortasında öldürüldü; 5 dk kira dolunca görev geri alındı (deneme 1, dışlanan canli-a); canli-b (llama3.2:3b) aldı ve bitirdi (done, performed_by canli-b). Aynı makinede iki ayrı ajan süreci; farklı makineler arası değil.

## 5. Ekibin doldurması gerekenler ve hocaya sorulacaklar
Ayrıntılı liste: `docs/scrum/ekip-doldurmali.md`. Özetle:
- 16 Aralık Sprint Review'da hocanın geri bildirimi ve önceki review geri bildirimleri.
- Retrospektif puanları ve notları.
- Gerçek çalışma saatleri ve toplantı tarihleri.
- Demo videosu bağlantısı.
- Trello paylaşım onayı ve ekran görüntüleri.
- Sprint 2–5 burndown grafikleri.
- Teslim tarihi ve sürüm etiketi.
- Kullanılan diğer yapay zekâ araçları.
- Canlı demo sonuçları (iki gerçek ajan, görev ortasında ajan durdurma).

Hocaya sorulacaklar:
- **Boş arama:** FR-17 "sonuç yok" diyor, 5.2 "tüm kitaplar" diyor. Hangisi geçerli?
- **Son eklenenler:** FR-11 10 kitap diyor, 5.3 3 kitap diyor. Hangisi geçerli?

## 6. Final demo kontrol listesi
1. Master ve Ollama açık; `/api/health` yanıt veriyor; pano ajanları gösteriyor.
2. En az iki gerçek makinedeki ajan bağlı (Tailscale ya da aynı ağ).
3. Hoca PDF'i yükleniyor, analiz uç noktaları ve sayfaları gösteriyor.
4. Görevler birden fazla ajana dağılıyor; seçim gerekçesi görünüyor.
5. Bir ajan görev ortasında durduruluyor; görev kira süresi dolunca başka ajana geçiyor.
6. İnceleme ve düzeltme görevleri ve proje git deposundaki commit'ler gösteriliyor.
7. Uygulama açılıyor; kayıtlar ekleniyor; 400 ve 409 mesajları belgedeki ifadelerle geliyor.
8. "Revize et" ile küçük bir değişiklik isteniyor ve sonucu uygulamada deneniyor.
9. ZIP indiriliyor, başka bir klasörde `calistir.py` ile açılıyor ve veri orada.
10. Performans panosu ve CSV gösteriliyor; hız "Ollama ölçümü" ya da "ölçülmedi" olarak görünüyor.
