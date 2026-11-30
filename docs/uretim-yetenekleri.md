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

30 Kasım güncellemesi: ödeme ve kayıt servisleri artık denenmiş iskeletlerden kurulur (6 dil, veritabanlı). Güncel ölçümler ve sınırlar:
[sohbetten-gelistirme.md](sohbetten-gelistirme.md). Aşağıdaki eski sonuçlar (Node 16/28, Go ve Java başarısız) önceki, modelin baştan yazdığı yönteme aittir.
