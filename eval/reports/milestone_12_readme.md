# Kitap Listesi

## Proje Açıklaması
Kitap Listesi, FastAPI ve SQLite kullanarak geliştirilen basit bir kitap listesi uygulamasıdır. Bu projede GET ve POST API rotaları sunularak kitapları listeleme ve ekleme işlemlerini gerçekleştirebilirsiniz.

## Kurulum Talimatları
1. **Python 3.8 veya daha yüksek sürümünü** yükleyin.
2. **Proje klasörüne gidin** ve terminali açın.
3. **Bağımlılıkları yüklemek için** aşağıdaki komutu çalıştırın:
   ```bash
   pip install -r requirements.txt
   ```

## Kullanım Yönergeleri
### API Kullanımı
1. **Kitapları Listeleme**
   - **URL:** `/api/kitaplar`
   - **HTTP Method:** GET
   - **Örnek Response:**
     ```json
     [
       {
         "id": 1,
         "isim": "Kitap Adı",
         "yazar": "Yazar Adı",
         "sayfa_sayisi": 200
       }
     ]
     ```

2. **Kitap Ekleme**
   - **URL:** `/api/kitaplar`
   - **HTTP Method:** POST
   - **Request Body:**
     ```json
     {
       "isim": "Kitap Adı",
       "yazar": "Yazar Adı",
       "sayfa_sayisi": 200
     }
     ```
   - **Örnek Response:**
     ```json
     {
       "id": 1,
       "isim": "Kitap Adı",
       "yazar": "Yazar Adı",
       "sayfa_sayisi": 200
     }
     ```

### Web Uygulaması Kullanımı
1. **Uygulamayı Çalıştırma**
   - Terminalde aşağıdaki komutu çalıştırın:
     ```bash
     uvicorn app:app --reload
     ```
   - Tarayıcınızda `http://127.0.0.1:8000` adresine gidin.
   - Ana sayfada kitapları listeleme ve ekleme işlemlerini gerçekleştirebilirsiniz.

## Dosya Yapı
- `app.py`: FastAPI uygulamasının ana dosyası, GET ve POST /api/kitaplar rotalarını içerir.
- `README.md`: Proje açıklaması, kurulum talimatları ve kullanım yönergeleri içeren dosya.
- `requirements.txt`: Projenin bağımlılıklarını listeleme dosyası.

## Bağımlılıklar
- `fastapi==0.165.0`
- `python-multipart`

Bu projeyi kullanarak kitap listesi oluşturmak ve yönetmek için basit bir çözüm sunuyoruz.