# Yerel yapay zeka ile neler üretilebiliyor

Ölçüm ortamı: RTX 4060 Laptop 8 GB, 32 GB RAM, `qwen3.5:9b` (tamamen ekran kartında). Tarih: 29-30 Kasım 2026.
Sonuçlar bu makineden; model ve donanım değişirse değişir. Model ağırlıkları eğitilmedi: iyileştirmeler platforma eklenen araçlar, denetimler ve onarım adımlarıdır.

## 1. Çok sayfalı web uygulamaları

Nasıl istenir (hepsi çalışır):

- Kısa istek: "kuaför için bir site istiyorum", "spor salonu için sistem istiyorum". Sayfaları platform planlar, planı yazar ve `PLAN.md` olarak saklar.
- Ayrıntılı istek: `Ekranlar: A, B, C.` ardından her ekranda ne olacağı.
- Süreli istek: "15 dk'm var, klinik sitesi oluştur". Ölçülen: 15 dakikalık sınırda 8 dk 16 sn.

Hazır parçalar: tablo (arama, sıralama), form, grafik, kart galerisi, koltuk haritası, takvim, pano, durum adımları, anahtar, kaydırıcı, çizgi simgeler.

Her ekran gerçek tarayıcıda denenir: sayfa hatası, boş ya da kod basılan ekran, boş tablo/grafik/kart, hiçbir şey yapmayan düğme, istenen öğe eksikliği. Düzelemeyen ekran yerine veri tablosu konur ve bu açıkça yazılır.

Nerede zayıf:

- Referans tasarıma birebir uyum yok; yerleşim ve ayrıntılar farklı çıkar.
- Bazı ekranlar veri alan adı uyuşmazlığından eksik kalabilir (`undefined`, boş sütun).
- Bir proje yaklaşık 5-17 dakika sürer.
- Veriler tarayıcıda tutulur; sunucu ve kullanıcı girişi yoktur.

## 2. Değiştirme ("geliştir")

Gündelik cümleler yeter: "fiyat listesini koymamışsın, tablo olsun", "koyu mor tema", "yorumlar sayfası ekle".
Yalnız ilgili sayfa yeniden yazılır ve tarayıcıda denenir. Bozuk çıkarsa eski hâli kalır. Ekran görünür biçimde değişmediyse "yapamadım" denir; istenen şey zaten varsa söylenir.

## 3. Backend servisleri

Diller: Python, Node.js, Go, Java, Rust, C#. Derleme ve çalıştırma internete kapalı Docker içinde.

Doğrulama platformun kendi kara kutu testleriyle HTTP üzerinden yapılır; model kendi kendini notlamaz.

- Ödeme altyapısı (test modu): idempotency, kart reddi, tahsilat durumu, kısmi iade ve sınırı, imzalı webhook, kart numarasını reddetme (24 kontrol).
- Diğer konular (stok, randevu, kütüphane...): kaynaklar ve alanlar çıkarılır; ekle/listele/güncelle/sil ve doğrulama testleri üretilir.

Ölçülen sonuçlar:

| İstek | Sonuç |
|---|---|
| "bana bir ödeme altyapısı oluştur" (Python) | 24/24, 3,5 dk, 5. denemede |
| "node.js ile stok takip REST API" | 16/28, eksik |
| "go ile bir ödeme API'si yaz" | başarısız: import düzeltmesinden sonra da modelin tip hataları (metin/bayt karışıklığı) yüzünden derlenmedi |
| "java ile ödeme servisi yaz" | derleme ve yönlendirme hataları, başarısız |

Nerede zayıf:

- En güvenilir dil Python. Java ve Go'da yerel model sık tip ve yönlendirme hatası yapıyor.
- Servis tek iş kuralı dosyasıdır; veriler bellektedir, kalıcı veritabanı ve kullanıcı yetkilendirmesi yoktur.
- Ödeme servisi gerçek bankaya bağlanmaz. Gerçek sağlayıcı için kendi anahtarınla `charge` işlevini bağlaman ve güvenlik incelemesi yaptırman gerekir.
- Rust ve C# yalnız altyapı denemesinden geçti; modelle henüz üretim ölçülmedi.

## 4. İyileştirme yeri olanlar

- Java/Go için hazır yardımcılar (imza, kimlik, JSON okuma) ve tipli iş kuralı iskeleti.
- Servislerde kalıcı veritabanı (SQLite) ve kullanıcı girişi.
- Web uygulamasını üretilen servise bağlama (tam yığın).
- Daha büyük bir model (8 GB'a sığmıyor; daha güçlü ekran kartı gerekir).
