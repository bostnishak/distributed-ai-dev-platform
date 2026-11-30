# Sohbetten geliştirme, çalıştırma ve analiz

Ölçüm ortamı: RTX 4060 Laptop 8 GB, 32 GB RAM, Windows 11, Docker 29, yerel Ollama modelleri. Tarih: 30 Kasım 2026.
Projenin altındaki ayrı "Geliştir" kutusu kaldırıldı: bir proje kurulduktan sonra her şey aynı sohbete yazılır.

## Sohbet komutları

| Yazılan | Olan |
|---|---|
| `projeyi çalıştır`, `localhost linki ver` | İnternete kapalı kapta açılır, `127.0.0.1` adresi verilir. Veriler projenin `.data` klasöründe kalır. |
| `ağa aç` | Aynı ağdaki cihazlar için IP adresi de verilir (giriş yoksa herkes değiştirebilir). |
| `projeyi durdur`, `logları göster` | |
| `terminalde: python main.py` | Tek komut, internetsiz kapta, projenin kopyasında; bilgisayara dokunmaz. |
| `docker durumu`, `docker aç`, `ollama aç` | Bu bilgisayarın durumu; kapalıysa açar. |
| `veritabanı ekle` | Çok sayfalı web uygulamasına SQLite arka ucu; servislerde SQLite/PostgreSQL/MySQL şema dosyaları. |
| `git status`, `komut çalıştır: ...`, `sen yap: ...` | Bilgisayarda terminal ve Git işi (aşağıya bak). |
| `sunucuya dağıt: kullanici@sunucu` | SSH ile projeyi sunucuna gönderip Docker Compose ile kurar (aşağıya bak). |
| `paket kur: qrcode` | Python projesinin kabına kurulur (bilgisayara değil). |
| `commit at`, `github'a at`, `github nasıl bağlanır` | Aşağıya bak. |
| `go ile yaz` (servislerde) | Aynı kaynaklar ve testlerle o dilde yeniden kurulur. Web uygulamaları başka dile çevrilemez, bu söylenir. |
| `yönetim ekranı yap`, `koyu tema, menü solda` (servislerde) | Gerçek API ile çalışan ekran; model yalnız görünümü seçer. |
| `... listeleyen bir rapor ekle` (Python/Node) | İşlev yazılır; eski testler ve el hesabıyla verilen örnek geçerse kalır. Eksik alan varsa veritabanına eklenir. |
| `projeyi docker ortamında çalıştır ve test et` | Açar, gerçek istekler gönderir, her komutu ve cevabı gösterir. |
| `veritabanı durumu`, `sql: SELECT ...` | Bütünlük denetimi, tablolar, yalnız okuma sorgusu. |
| `ci/cd ekle`, `pipeline çalıştır`, `pipeline durumu` | Dockerfile, compose, GitHub Actions; aynı adımlar yerelde; depo varsa sonuçlar. |
| `otomatik gönder` | Sonraki sohbet değişiklikleri commit'lenip gönderilir; `otomatik gönderimi kapat`. |
| `önce mimariyi göster: ...` | Kod yazılmadan `ARCHITECTURE.md` (şema, sayfalar, veri, sorular); `onaylıyorum` yazınca kurulur. |

Bu komutlar yalnız sunucunun çalıştığı bilgisayardan (ya da yönetici oturumu/anahtarıyla) kabul edilir ve yalnız
kullanıcının kendi kısa mesajı tetikler.

### Terminal ve Git ("sen yap")
- Komutu sen yazarsan (`git ...`, `gh ...`, `komut çalıştır: ...`, `bilgisayarda: ...`) hemen çalışır; silen ya da geri alınamayan komut önce `evet` ister.
- İsteği anlatırsan (`sen yap: ...`, `yeni bir dal aç`, `son commit'i geri al`) model komut önerir; komutlar aynen gösterilir.
  Yalnız okuyanlar hemen çalışır, diğerleri `evet` yazılmadan çalışmaz.
- Hiç çalışmayanlar: disk/sürücü silme, parola ve anahtar okuma, indirilen betiği doğrudan çalıştırma, güvenlik ve sistem ayarı.
  Bu liste bir yedek önlemdir; asıl güvence komutu görüp onaylamandır.
- Proje klasöründe (proje yoksa `data/terminal`) çalışır; Git üst klasördeki depoya çıkamaz; platformun kendi anahtarları komuta verilmez.
- Etkileşimli komut (parola ya da soru soran) çalışmaz; süre sınırı 3 dakika.

### Sunucuya dağıtım
- Gerekenler: sunucuda Docker ve Compose, senin SSH anahtarın, sunucunun parmak izini bir kez senin onaylaman. Parola yazılmaz.
- Uygulama varsayılan olarak yalnız sunucunun içinden açıktır; `herkese açık` yazılırsa dışarı açılır (HTTPS kurulmaz).
- Veritabanı ve uygulama parolaları ilk dağıtımda sunucuda üretilir; veriler yeniden dağıtımda kalır.
- Deneme gerçek bir uzak sunucuyla değil, bu bilgisayarda geçici bir "sunucu" kabıyla (SSH + Docker, MySQL'li servis) yapıldı.

### Uzun sohbet
Aynı sohbette yüzlerce mesaj sonra da proje bulunur ve eski istekler hatırlanır: sayfa geçmişin tamamını kısaltarak gönderir,
sunucu eski isteklerin listesini modele verir. 120 revizelik denemede ilk istek, verilen ad ve para birimi doğru hatırlandı.
Çok eski uzun yanıtların metni kısaltılır; kelimesi kelimesine geri gelmeyebilir.

### GitHub
- Her projenin kendi deposu olur. Giriş bilgisayardaki Git/`gh` girişidir; sohbete parola ya da token yazılmaz.
- Depo yoksa hiçbir şey gönderilmez ve açılmaz: "önce depo açılmalı" denir. Açmak için ayrıca `github deposu aç` yazılır.
- Yeni depo, aksi istenmedikçe **gizli** açılır. Dosyalarda gizli anahtar görülürse hiçbir şey gönderilmez.
- Gerçek GitHub'da denendi (sahibinin izniyle): gizli depo açıldı, MySQL'li servisin Actions testleri ve ghcr imaj yayını geçti; dal açma, birleştirme ve gönderme sohbetten yapıldı.

## Hazır ve denenmiş yapılar

Küçük yerel modelin güvenilir yazamadığı parçalar platformun test edilmiş iskeletlerinden gelir; modele konuya özel
kısım bırakılır. Bunlar sahte veri değildir, ama "modelin her şeyi baştan yazdığı" da söylenemez.

| İstek | Platformun hazırı | Modelin yaptığı | Ölçülen |
|---|---|---|---|
| Ödeme altyapısı | 6 dilde sunucu, kurallar, kalıcı kayıt | yok | 6 dilde 24/24 |
| Kayıt servisi (stok, kitaplık...) | 6 dilde CRUD, veritabanı, Python/Node'da giriş | kaynak ve alanlar; Python/Node'da iş kuralı | 6 dilde 19/19; girişli 25/25; PostgreSQL 19/19 ve 24/24 |
| Sınav net hesaplayıcı | sayfa ve hesap | web kaynaklarından test dağılımı | KPSS 60/60, TYT 40/20/40/20 doğru çıktı |
| Dosya seçip işleme (görüntü, CSV, PDF, ses) | sunucu, sayfa, dosya seçici | `process()` işlevi, örnek dosyayla çalıştırılır | OpenCV uygulaması gerçek resimde çalıştı |
| Kamera / mikrofon kaydı | sayfa | yok | sentetik aygıtla çalıştı |
| CSV derin analizi | tüm ölçümler ve grafikler | yalnız yorum (uydurma sayı varsa atılır) | gizlenen düşüş bulundu |

Veritabanı: Python ve Node servisleri SQLite; Go, Java, Rust, C# servisleri `data/db.json` dosyası kullanır.
PostgreSQL ve MySQL yalnız Python servisinde bağlıdır (gerçek sunucularda testler, yeniden başlatma ve salt okunur sorgu denendi).

## Uçtan uca canlı senaryolar (30 Kasım)

| Proje | Adımlar | Sonuç |
|---|---|---|
| Kitap stok servisi | Python → Node → ekran → koyu tema → az stok raporu → SQL → Docker testi → commit/push → CI/CD | Hepsi geçti; arayüzden girilen 3 kitapta rapor doğru 2 kitabı sıralı getirdi. Pipeline 32/32. |
| Ödeme altyapısı | Go → Java → Rust / Python → ödeme ekranı → gerçek tahsilat ve iade → CI/CD | Her dilde 24/24; akış 5/5; istenen taksit özelliği için "dosya değiştirmedim" dendi. |
| Spor salonu web | kısa istek → dil itirazı → mor tema → yeni sayfa → SQLite → Docker → CI/CD | İlk üretimde 4 ekranın 3'ü yazılamadı (veri tablosu kondu, söylendi). Diğer adımlar düzeltmelerden sonra geçti; üretim 13 dakika sürdü. |

### Sonradan tamamlananlar ve bulunan hatalar
- Proje ayar dosyası yanlış adla aranıyordu: **veritabanlı servislerin testleri aslında SQLite ile koşmuş**, dosya da GitHub'a gidecekti. Düzeltildi.
- "Python ile ... servis" isteği masaüstü programı sanılıyor, kurulum "different Context" hatasıyla yarıda kalıyordu. Düzeltildi.
- Yeni eklenen sayfadaki form Kaydet'e basınca hata veriyordu ama "sorunsuz" deniyordu. Denetim artık formları doldurup gönderir.
- Veri analizinde model yorumu, yuvarlanmış sayı yüzünden hep atılıyordu.

Hâlâ denenmeyenler: gerçek bir uzak sunucuya dağıtım, ağdan (IP) başka bir cihazla erişim (aynı bilgisayardan ve ayrı bir kaptan denendi),
gerçek kamera ve mikrofon.

## Bilinen sınırlar
- Çok ekranlı web uygulamalarında yerel model bazı ekranları yazamıyor; yerine veri tablosu konuyor.
- Servislerde yalnız kanıtlanabilen değişiklikler yapılır (dil, ekran, rapor/işlev, kural); diğer istekler reddedilir.
- Web panellerindeki kayıtlar modelin yazdığı **örnek veridir**.
- Ödeme test modundadır; `tok_decline` dışındaki her belirteç başarılı sayılır.
- Dosya işleme uygulamasında "örnek dosyada çalıştı" sonucun doğru olduğunu kanıtlamaz; renk kodu gibi ayrıntılar kötü çıkabiliyor.
- Akış diyagramında küçük model kimi zaman iki yola ayrılmayan soru çiziyor; platform bunu uyarı olarak yazar, her zaman düzeltemez.
- Sonradan eklenen sayfa hatasız açılsa da mantığı yanlış olabilir (denemede "geciken üyeler" süzgeci ters yazıldı).
- Algoritma ve kuram sorularında model olgusal hata yapabiliyor (denemede bir kütüphanenin yöntemini yanlış adlandırdı).
- Sınav yapısı her yıl değişebilir; resmi kılavuzdan doğrulanmalı. Puan (katsayılı) hesaplanmaz.
- Kamera ve mikrofon önizleme çerçevesinde ve IP adresinden çalışmaz; `127.0.0.1` adresinden çalışır.
