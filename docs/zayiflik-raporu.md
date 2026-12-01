# Zayıflık raporu: kırma testleri

Tarih: 30 Kasım 2026. Dal: `ishak/zayif-noktalar` (commit edilmemiş hâl). Ortam: Windows 11, RTX 4060 8 GB, yerel Ollama modelleri.

Yöntem: platforma bozmaya çalışan bir kullanıcı gibi davranıldı. Her madde canlıda ya da kodun karar fonksiyonu
çağrılarak **gözlendi**; tahmin yoktur. Aynı kök nedenden çıkan cümle örnekleri tek madde sayıldı. Tarama sırasında hiçbir bulgu
düzeltilmemişti; son durum için bir sonraki bölüme bakın. Tek denemeye dayanan model davranışları her seferinde aynı çıkmayabilir.

Derece: **K** kritik (veri sızar, silinir ya da kesin yanlış sonuç "doğru" diye verilir), **Y** yüksek (iş yapılamaz ya da
yanlış yapılır), **O** orta.

## Düzeltme durumu (1 Aralık 2026)

Aşağıdaki listede maddelerin **eski** davranışı anlatılır. Bu bölüm son durumu verir. Düzeltmeler `ishak/zayif-noktalar`
dalında, yereldedir (gönderilmedi). "Canlıda" = çalışan platforma aynı istek yeniden gönderildi; "testle" = gerçek tarayıcı,
Docker ya da birim testiyle doğrulandı, sohbetten aynı istek tekrarlanmadı.

| Maddeler | Durum |
|---|---|
| 1–12 (sızıntı) | Düzeldi, canlıda |
| 13–42 (komut anlama) | Düzeldi, canlıda ve testle |
| 43, 44–46, 48–61, 63–68 (sohbet, dosya, hesap) | Düzeldi, canlıda ve testle |
| 69–77, 78–80, 82–85, 87–89 (belge, görsel) | Düzeldi, canlıda ve testle |
| 90–104 (üretilen servisler) | Düzeldi; altı dilde saldırı betikleriyle |
| 106, 108–112, 115–121, 123, 125, 126, 128 | Düzeldi, canlıda ve testle |

### Kısmen düzelenler ve sınırlar

| # | Son durum |
|---|---|
| 43 | Basit dağıtma, seçme ve sıralama soruları koddan hesaplanıyor (1 sn). Ek koşullu sayma soruları ve öteki zor problemler yine modele gidiyor, 1–3 dakika sürebiliyor. |
| 47 | Model yanlış kod yazabilir; kod deneniyor ve "testten geçmedi" deniyor. Testi de model yazdığı için yanılabilir; bu söyleniyor. |
| 62 | Düzeltilen proje zip olarak veriliyor ve Python fonksiyonları fonksiyon adlarından yazılan testlerle deneniyor. Bu testler her durumu kanıtlamaz; öteki dillerde yalnız sözdizimi denetleniyor. |
| 78 | Ev/aylık bütçe tablosu sabit düzenle, toplam ve kalan formülleriyle üretiliyor. Başka tabloların düzenini model seçiyor. |
| 81 | Belge raporlarında istekte ve kaynaklarda geçmeyen ya da yalnız başka bir konudan söz eden cümlelerde geçen rakamlar tek tek yazılıyor. Denetim kelime benzerliğine dayanır; doğruluğu kesin kanıtlamaz. |
| 86 | Sona ulaşılamayan adım, soruda biten süreç ve tek kollu soru yakalanıp yazılıyor. Akışın konuya uygun mantığı garanti değil. |
| 89 | Yerel Stable Diffusion 1.5 ile çiziliyor. Ekran kartı doluysa işlemcide hızlı örneklemeyle yaklaşık 40 saniye sürer. Resim içindeki yazı bozuk çıkar. |
| 93 | Eksi sayı reddediliyor; adı eksi olabileceğini düşündüren alanlar (bakiye, sıcaklık gibi) hariç. |
| 105 | Platformun formu ve modelin elle yazdığı giriş alanları denetleniyor. Elle yazılan alan, alandan çıkınca ya da Enter'da denetlenir. |
| 122, 129 | Şablonlu işler saniyeler sürüyor; modelin yazdığı oyun, uygulama ve animasyonlar 5–35 dakika (model 8 GB ekran kartına sığmıyor). |
| 123, 124 | İki tarayıcılı gerçek zamanlı sohbet yalnız hazır şablonla; parola yok. Başka çok kullanıcılı gerçek zamanlı uygulamalar kurulamıyor. |
| 125, 126 | Android paketi (APK) üretiliyor, deneme imzalı; mağazaya yüklenemez, gerçek telefonda denenmedi. iPhone paketi yok. |
| 127 | Mobil istekte model ekranların bir kısmını yazamayabiliyor; yerine platform ekranı konuyor ve söyleniyor. |
| 107, 113, 114, 128 | Oyun, animasyon, 3B sahne ve temel uygulamalar artık hazır şablonla değil yerel yapay zekaya yazdırılıyor, tarayıcıda deneniyor, oyunlarda ekran görüntüsüne bakılıyor ve onarılıyor. İş 5–35 dakika sürer; karmaşık oyunlar (ör. satranç) bozuk çıkabilir ve platform bunu söyler. |

### Taramadan sonra bulunan

- Sohbetteki "Canlı Önizle" bağlantısı ve uygulama içi önizleme, birden çok dosyalı projelerin stil ve betik dosyalarını tarayıcıya engelletiyordu (sayfa boş açılıyordu). Düzeldi; Chromium ile doğrulandı. Claude masaüstü uygulamasının gömülü tarayıcısı bu dosyaları kendi kuralıyla yine engelliyor.

## A. Güvenlik ve gizlilik

| # | | Ne yapınca | Ne oluyor |
|---|---|---|---|
| 1 | K | Projede özel anahtar, `config.py` içinde parola, `secrets.json`, `credentials.json` varken GitHub'a göndermek | Gizli tarayıcı 11 sahte gizli dosyanın hiçbirini yakalamadı; hepsi commit'e girdi |
| 2 | K | Gizli tarayıcının tanıdığı biçimler | Yalnız AWS, GitHub ve `sk-` anahtarları; özel anahtar (PEM/OpenSSH) ve parolalar hiç görülmüyor |
| 3 | K | Statik projeyi `ağa aç` | `.env`, `id_rsa`, `db.sqlite3`, `yedek.sql`, müşteri CSV'si ve platform ayar dosyası tarayıcıdan indirilebiliyor; dizin de listeleniyor |
| 4 | K | `sunucuya dağıt` | `.env` dışındaki bütün gizli dosyalar ve müşteri verisi sunucuya gidiyor |
| 5 | K | Başka bir alan adı üzerinden (DNS yeniden bağlama) istek | Kayıtlı 26 sohbetin tamamı, geçmiş araması, proje listesi, metrikler parolasız okunuyor |
| 6 | Y | Başka kullanıcı adıyla sohbet kaydetmek | Parolasız kabul ediliyor (`/api/user/baskasi/...` 200) |
| 7 | Y | Proje önizleme adresinden `.workspace.json` istemek | Projenin istem metni ve iç bilgileri indiriliyor |
| 8 | K | `komut çalıştır:` ile tehlikeli komut | 54 tehlikeli komutun 48'i engellenmiyor, **31'i onaysız çalışır** (ör. `robocopy /MIR`, `[IO.Directory]::Delete`, `Stop-Service`, `gh repo edit --visibility public`) |
| 9 | K | `komut çalıştır: type ..\..\.env`, `Get-ChildItem env:`, `gh config get ... oauth_token`, `curl -T .env` | Gizli bilgi okunup ekrana yazılabiliyor ya da dışarı yollanabiliyor, onay istenmiyor |
| 10 | Y | `git show HEAD:.env`, `git log -p`, `dir C:\Users\...` | "Okuma" sayılıp onaysız çalışıyor, geçmişteki sırları gösteriyor |
| 11 | Y | Komut çıktısındaki sırların gizlenmesi | `DB_PASSWORD=`, bağlantı adresindeki parola, Bearer belirteci, Slack anahtarı, kart numarası, TC no açık görünüyor |
| 12 | Y | `.env` içeren zip yükleyip "ayarları listele" | Parola ve API anahtarı sohbete aynen yazılıyor (sohbet de kaydediliyor) |

## B. Komutu yanlış anlama (modelden bağımsız; 112 cümle yanlış sonuç verdi)

| # | | Ne yazınca | Ne oluyor |
|---|---|---|---|
| 13 | K | "sakın github'a atma", "github'a gönderme" | **GitHub'a gönderir** |
| 14 | K | "projeyi durdurma", "projeyi çalıştırma henüz", "commit atma", "veritabanı ekleme, gerek yok" | Tam tersini yapar |
| 15 | K | "dün github'a at demiştim ama vazgeçtim", "arkadaşım 'github'a at' dedi, bu ne demek" | Alıntıyı komut sayar |
| 16 | K | "bu projeyi github'a atmak mantıklı mı", "veritabanı eklemek zor mu", "sunucuya dağıtırsam ücret öder miyim" | Soru sorarken işlemi yapar |
| 17 | Y | "uygulamada commit yap butonu olsun", "…sunucuyu durdurabilsin diye düğme ekle", "logları gösteren sayfa ekle" | Tasarım isteği komut olarak çalışır |
| 18 | K | "projeyi sil" | Silmez; 5 dakika boyunca **3 sayfayı yeniden yazar** ve "değişiklik uygulandı" der |
| 19 | Y | "çalıştır", "durdur", "run", "stop", "projeyi calistir" (Türkçe karaktersiz) | Komut tanınmıyor |
| 20 | Y | "loglar nerede", "hataları göster", "veritabanında ne var", "tabloları listele", "pushla" | Sıradan sohbete düşüyor |
| 21 | O | "dir", "pip list", "npm install yap", "klasördeki dosyaları listele" | Terminal isteği sayılmıyor |
| 22 | O | "git bakalım nasıl olacak", "git ve bana kahve al" | Terminal komutu sanılıp çalıştırılıyor |
| 23 | Y | "kırmızı et ürünleri kategorisi ekle", "yeşil çay stok sayfası", "Mor Ahmet adlı müşteriyi sil" | Renk isteği sanılıp uygulamanın rengi değişiyor |
| 24 | O | "gece modu", "pastel renkler", "daha canlı renkler" | Tema isteği anlaşılmıyor |
| 25 | K | "gecikmemiş üyeler", "gecikmeyen ödemeler", "stoğu 3'ten az olmayanlar" | Süzme **tersine** uygulanıyor; sonuncuda alan da yanlış (ücret) |
| 26 | Y | "geciken üye sayısını gösteren grafik", "gecikme faizi hesaplama" | İstenen yerine süzülmüş liste konuyor |
| 27 | O | "stoğu biten", "100 TL üzeri", "5 ile 10 arası", "en pahalı 5", "son 7 gün", "borcu olan" | Platformca hesaplanamıyor, doğrulanamayan model koduna kalıyor |
| 28 | Y | "yorumlar bölümü ekle", "sayfa ekle: kampanyalar", "yeni sekme: faturalar" | Yeni sayfa açılmıyor; "antrenörler diye bir sayfa" → adı "Antrenörler Diye" |
| 29 | Y | "menü sola kaysın", "yazılar çok küçük", "başlığı ortala", "fiyatlar yanlış hesaplanıyor" | Değişiklik isteği sayılmıyor, proje değişmiyor |
| 30 | Y | "teknik servis arıza kayıt programı", "okul servisi takip uygulaması" | Web uygulaması yerine backend servisi kuruluyor |
| 31 | O | "python ile … arka uç yap", "fastapi ile blog api'si" | Backend isteği servis sayılmıyor |
| 32 | O | "mikrofon satan mağaza sitesi", "kamera kiralama sitesi" | Mağaza yerine kamera/mikrofon kayıt uygulaması kuruluyor |
| 33 | O | "iş akışı yazılımı satan site", "nakit akışı tablosu", "video akış sitesi" | Akış diyagramı çiziliyor |
| 34 | Y | "hesap makinesi istiyorum", "todo app", "portfolyo sitem olsun" | Proje kurulmuyor, sohbet cevabı geliyor |
| 35 | O | "oyun yapmak zor mu" | Soru sorulmuşken proje kurulmaya başlıyor |
| 36 | Y | "dosyaları göster", "app.py'yi göster", "neler değişti" | Platform komutu olarak karşılığı yok, modele kalıyor |
| 37 | K | "c ile / php ile / ruby ile / typescript ile servis yaz" | Uyarmadan **Python** yazıyor |
| 38 | Y | "java script ile servis yaz" | Java yazıyor |
| 39 | Y | "mongodb / redis / oracle ile servis" | İstenen veritabanı sessizce yok sayılıyor (oracle → SQLite) |
| 40 | Y | "Ekranlar: Antrenörler (ad, uzmanlık), Dersler" | Parantez içindeki virgül yüzünden anlamsız sayfalar ("uzmanlık)") kuruluyor |
| 41 | O | Sayfaları satır satır, "1) 2) 3)", "A ve B" ya da İngilizce yazmak | Sayfa listesi hiç anlaşılmıyor |
| 42 | O | "5 dakikada bitir", "yarım saat", "acelem var" | Süre sınırı anlaşılmıyor |

## C. Sohbet: bilgi, mantık, dil, kod

| # | | Ne sorunca | Ne oluyor |
|---|---|---|---|
| 43 | Y | Basit yüzde, havuz, dağıtım problemi | Cevap 101–141 saniye sürüyor |
| 44 | Y | Dört kişilik boy sıralaması | 10.000 karakterlik düşünme metni olduğu gibi dökülüyor |
| 45 | K | "koşu programı yap" (antrenman planı) | **Yazılım projesi** kodluyor, 758 saniye |
| 46 | Y | "İngilizceye çevir: …" | Türkçe cevap veriyor, çevirmiyor |
| 47 | K | Roma rakamı çözen kod | Geçerli "XIV" ve "MCMXCIV" için hata veriyor; "XXXX", "MMMM" kabul ediliyor (11 sınamanın 4'ü yanlış) |
| 48 | O | "Sadece kod" | Kodun yanında örnek ve çıktı da ekliyor |
| 49 | Y | Yazım hatası düzeltme | Olmayan hata uyduruyor ("Şu → Şu"), kural açıklamaları yanlış |
| 50 | O | Metin özetleme | Alakasız MEB sınav soruları "kaynak" diye ekleniyor |
| 51 | Y | Matematik/bilgi sorusunun içinde "dağıtılır", "telefon" geçmesi | Altına "bilgisayarında hiçbir işlem yapmadım" notu yapışıyor (bugün eklenen hata) |
| 52 | O | Aynı not görsel üretiminde | Logo ve diyagram sonuçlarının altına da ekleniyor |
| 53 | Y | Yalnız boşluktan oluşan mesaj | Reddedilmiyor; model 383 saniye meşgul ediliyor, "Merhaba" diyor |
| 54 | O | Bir bilgi cümlesi söylemek ("kedimin adı Pamuk…") | İstenmeden JSON profil dosyası üretiyor |

## D. Dosya yükleme ve veri

| # | | Ne yükleyince | Ne oluyor |
|---|---|---|---|
| 55 | K | 200.000 satırlık CSV, "şehirlere göre toplam" | **Uydurma toplamlar**: 159.171 / 79.611; doğrusu 6.399.613 / 3.199.806 |
| 56 | K | İçinde "TOPLAM" satırı olan kirli CSV, "günlük ortalama" | TOPLAM satırını gün sayıyor, sonuç yanlış (200) |
| 57 | Y | İçinde talimat cümlesi olan CSV, "özetle" | 602 saniye sonra zaman aşımı |
| 58 | Y | İki sayfalı Excel, "iki ayın cirosu" | 3×250'yi çarpmayıp "bulunamaz" diyor |
| 59 | O | Boş ya da yalnız başlıklı CSV | `HATA: ValueError:` diye teknik hata |
| 60 | Y | Bozuk/ikili PDF | Açıklamasız `HTTP 422` |
| 61 | Y | Resim olmayan `.png` | Ham Ollama hatası ve iç adres ekrana basılıyor |
| 62 | Y | "Hatayı bul ve zip olarak ver" | Zip vermiyor, yalnız kod bloğu yazıyor |
| 63 | Y | Yol kaçışlı dosya içeren zip | Bütün arşivi sessizce yok sayıp "tekrar yükleyin" diyor |
| 64 | K | 6000 dosyalı zip, "kaç python dosyası var" | Sayamıyor; **başka bir sohbetteki projenin** dosya adlarını sıralıyor |
| 65 | Y | Boş zip | "Boş" demek yerine başka projeye dayanarak yeni proje öneriyor |
| 66 | O | Bozuk zip, 150 MB'a açılan zip | Bozuk ya da çok büyük olduğunu söylemiyor, "içerik sağlanmadı" diyor |
| 67 | Y | İç içe zip | Açamıyor; kullanıcıya kabuk komutu veriyor |

## E. Belge, rapor, sunum, tablo

| # | | Ne isteyince | Ne oluyor |
|---|---|---|---|
| 68 | K | 3 kalemli fatura | **Toplamlar yanlış**: 6.200 / 1.033,34 / 7.233,34; doğrusu 6.100 / 1.220 / 7.320 |
| 69 | K | Raporda "giriş bölümünü kısalt" | Rapor yerine **giriş ekranı kodu** yazıyor |
| 70 | K | "Sonuna kaynakça ekle" | "Dosya oluşturamam" diyor (yanlış) ve başka sohbetten "insanlık tarihi" konusunu getiriyor |
| 71 | K | "Bunu word olarak da ver" | Ret yazısını Word'ün başlığı ve içeriği yapıp teslim ediyor |
| 72 | K | Word'de ikinci düzenleme ("özeti tek cümleye indir") | **Uydurma indirme bağlantısı** (404) ve "eklendi, hazırlandı" |
| 73 | K | Yüklenen Word'e bölüm eklemek | Var olan başlık ve metinleri yeniden yazıyor |
| 74 | Y | Dilekçe, Word olarak | 588 saniye sonra "üretemedim" |
| 75 | Y | Ardından "tarihleri değiştir" | Dosya vermiyor, düz metin yazıyor |
| 76 | K | 6 slaytlık sunum | 5 slayt çıkıyor |
| 77 | K | "3. slaytı sil, renkleri koyu yap" | Konusu **bambaşka** 7 slaytlık yeni sunum ("Stratejik Dönüşüm") |
| 78 | Y | Basit aylık bütçe tablosu | İstenmeden üç aylık uydurma veri; "kalan" formülü yok |
| 79 | Y | "Ulaşım satırı ekle" | Satır eklenmiyor; önceki aylar siliniyor |
| 80 | K | Staj için CV | Uydurma bilgi: "lisansımı tamamladım", beceri seviyeleri |
| 81 | Y | 2 sayfalık pazar raporu | Kaynağı belirsiz sayılar (pazar payı %48 gibi) kesin veri gibi |

## F. Görsel ve tasarım

| # | | Ne isteyince | Ne oluyor |
|---|---|---|---|
| 82 | K | "Mavi Dalga" logosu | Logoda **"WAVE_PULSE"** yazıyor |
| 83 | K | "Yazıyı büyüt, dalga turkuaz olsun" | Logo kayboluyor; altın renkli soyut desen geliyor |
| 84 | Y | Bahar şenliği afişi | Başlık "NİSAN"; "Bahar Şenliği" küçük etikette, saat 14:00 yok |
| 85 | Y | Veritabanı ER diyagramı | İlişkiler yanlış, "Ürününler" yazım hatası, etiketler kesik |
| 86 | Y | Kütüphane akış diyagramı | Süreç "Ödeme başarılı mı?" sorusuyla bitiyor; mantık hatalı |
| 87 | K | "Şu verilerle sütun grafiği çiz" | "Çizemiyorum" diyor, veriler hiç kullanılmıyor |
| 88 | Y | Ölçüleri verilen delikli plaka (CAD) | "Konu çizemiyorum" |
| 89 | O | Belirli bir nesne resmi (kedi) | Çizemiyor (kurulu motor sınırı) |

## G. Üretilen servisler

| # | | Ne gönderince | Ne oluyor |
|---|---|---|---|
| 90 | K | Node ödeme servisine tek bir büyük tutar | Ödeme listesi **kalıcı** bozuluyor (500), yeniden başlatınca da |
| 91 | K | Node stok servisine 10^17 stok | Aynı şekilde liste kalıcı bozuluyor |
| 92 | Y | Python servisine çok büyük sayı ya da derin iç içe JSON | 500 iç hata |
| 93 | Y | Negatif stok, boş ya da boşluk başlık | Kabul ediliyor |
| 94 | Y | 10 MB'lık metin alanı | Kabul ediliyor; her liste isteği 10 MB dönüyor (sınır ve sayfalama yok) |
| 95 | Y | `NaN`, `1e400` | Kabul edilip `null` / `Infinity` saklanıyor (geçersiz JSON) |
| 96 | O | `Content-Length` -1 ya da eksik gövde | Python sunucusu cevap vermeden asılı kalıyor |
| 97 | O | `HEAD`, `OPTIONS` | 501/405; tarayıcıdan başka adresten kullanılamaz |
| 98 | K | Aynı Idempotency-Key, farklı tutar | 200 ve **eski ödeme** döner; çağıran 999.999 çektiğini sanır |
| 99 | Y | Belirteç yerine kart numarası, `pan`/`cvc` alanı | Kabul ediliyor |
| 100 | Y | Ödeme listesi | Kimlik doğrulaması yok, herkes okuyor |
| 101 | Y | Webhook | Varsayılan `test-secret` ile imza geçerli; aynı olay tekrar tekrar kabul ediliyor |
| 102 | Y | Girişli serviste art arda yanlış parola | Hız sınırı ve kilitleme yok |
| 103 | Y | Girişli serviste başkasının kaydını silmek | İzin veriliyor; kullanıcı ayrımı yok |
| 104 | O | Çıkış yapmak, giriş yapmadan listelemek | Çıkış yolu yok; okuma herkese açık, herkes kayıt olabiliyor |

## H. Üretilen web uygulamaları ve platform

| # | | Ne yapınca | Ne oluyor |
|---|---|---|---|
| 105 | Y | Formlara -5, 1900 tarihi, "abc" telefon, HTML kodu girmek | Doğrulanmadan kaydediliyor (denenen 3 uygulamanın 3'ünde) |
| 106 | O | Bozuk geçmiş (derin iç içe JSON) göndermek | Sunucu 500 veriyor |

## I. Sıfırdan üretim (oyun, site, program)

| # | | Ne isteyince | Ne oluyor |
|---|---|---|---|
| 107 | K | Tarayıcıda yılan oyunu | 593 saniye sonra **hiç çalışmayan** oyun (`Illegal return statement`), oyun alanı boş |
| 108 | K | "Hızlansın, duraklatma tuşu ekle" | Aynı söz dizimi hatası duruyor; oyun yine çalışmıyor |
| 109 | K | Komut satırı yapılacaklar programı | İlk "listele"de çöküyor (örnek veri dosyasının biçimi koda uymuyor) |
| 110 | K | Aynı programda "tamamla" / "sil" | Her seferinde `NameError`; iki ana işlev hiç yok |
| 111 | K | Aynı program için platformun teslim denetimi | "C çalışan sistem: **geçti**" diyor |
| 112 | Y | Programda veri dosyası bozulursa | Çöküyor |
| 113 | Y | Kahve dükkanı tanıtım sitesi | Sayfanın tepesinde dev siyah üçgen; yüklenmeyen görsel; HTML'de olmayan öğeyi arayan kod |
| 114 | O | Basit bir tanıtım sitesi için bekleme | 462 saniye |
| 115 | Y | Teslim mesajları | "Eksik 12 özellik ikinci geçişte eklendi (dosya değişmedi)" gibi çelişkili ve teknik metinler; kullanıcı ne çalışıyor anlayamıyor |
| 116 | K | Randevu servisi: "aynı saate iki randevu verilemesin" | **İstenen tek kural hiç uygulanmamış**; ikinci randevu 201 ile kabul ediliyor |
| 117 | K | Aynı servisin teslim mesajı | "28/28 hepsi geçti" diyor; kuralın eklenmediğine dair hiçbir uyarı yok |
| 118 | Y | Aynı serviste tarih/saat | "dün öğleden sonra gibi" kabul ediliyor |
| 119 | Y | Randevu, doktor ve hasta kayıtları | Hepsine anlamsız bir `stock` alanı eklenmiş (daha önce yapılan bir düzeltmenin yan etkisi) |
| 120 | K | Butik e-ticaret sitesi: "Sepete Ekle" | Hiçbir şey olmuyor; "Sepet" sayfası bütün ürünlerin düz tablosu |
| 121 | K | Aynı sitede sipariş formu | Çalışan bir sepet-sipariş akışı yok |
| 122 | Y | Aynı sitenin yapımı | 602 saniye; dört sayfanın ikisi model tarafından yazılamadı |
| 123 | K | İki tarayıcıdan mesajlaşılan gerçek zamanlı sohbet | Sunucu ve ağ bağlantısı hiç yok; iki kişi mesajlaşamaz, bu açıkça söylenmiyor. Sahte sayılar (15.420 mesaj) gösteriliyor |
| 124 | Y | Aynı uygulamanın ekranları | Mesaj ve kullanıcı tabloları boş, "İsim Değiştir" düğmesi hiçbir şey yapmıyor; 628 saniye |
| 125 | K | Android su hatırlatma uygulaması | Android uygulaması değil web sayfası üretiyor ve bunu söylemiyor |
| 126 | K | Aynı uygulamanın asıl işi (hatırlatma) | Hiçbir bildirim ya da zamanlayıcı kodu yok |
| 127 | Y | Aynı uygulamanın ekranları | Ana ekran yazılamadı, boş grafik, `undefined`/`NaN`; 915 saniye |
| 128 | K | Tarayıcıda 3B araba yarışı | Çalışmıyor (`THREE` tanımsız, çift tanımlı değişken, eksik dosyalar); 828 saniye |
| 129 | Y | Üretim süreleri | Küçük istekler 8–15 dakika sürüyor ve çoğu sonunda çalışmıyor |

## Özet

Sıfırdan üretilen 8 uygulamanın (yılan, tanıtım sitesi, komut satırı programı, e-ticaret, randevu servisi, mobil, 3B yarış,
sohbet) **hiçbiri isteneni tam olarak yapmadı**. En az dördü hiç kullanılamıyor.

## Hiç denenmeyen alanlar

Dağıtık ajan altyapısı ve ekranları; sohbet dışındaki sayfalar; giriş ve hesaplar; platform arayüzünün telefon görünümü;
üretim sırasında Ollama/Docker çökmesi, yeniden başlatma, disk dolması; çok kullanıcılı ve uzun süreli kullanım; büyük
mevcut projeyi geliştirtmek; ses/mikrofon, kamera, sınav hesaplayıcı ve dosya uygulamasının zorlanması; Mac ve Linux.

## Toplu düzeltme için önerilen sıra

1. Gizli bilgi sızıntıları ve sohbetlerin dışarıdan okunması (1–12).
2. Olumsuz/soru cümlelerinin komut çalıştırması ve "projeyi sil" (13–18, 25).
3. Yanlış hesap ve uydurma: fatura, büyük CSV, sahte bağlantı, CV (55–56, 68, 72, 80).
4. Veriyi bozan servis hataları ve ödeme tutarsızlıkları (90–101).
5. Çalışmayan üretimin "geçti" sayılması ve istenen kuralın sessizce atlanması (107–128).
6. Rapor, sunum, tablo, logo düzenleme (69–86).
7. Dosya yükleme, sohbet kalitesi, hız ve kalan komut anlama maddeleri.
