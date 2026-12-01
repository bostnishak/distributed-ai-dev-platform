# Changelog

All notable changes to the **Distributed AI Software Development Platform (CM6453)** are documented in this file.
This project follows [Semantic Versioning](https://semver.org/) and [Conventional Commits](https://www.conventionalcommits.org/).

## [Yayınlanmamış] - Hazır uygulama kalmadı (2026-12-01)

- Hatırlatıcı, tanıtım sitesi, kamera/mikrofon sayfası ve çok ekranlı uygulamalar da yerel modele yazdırılır; tıklanınca bir şey yapmayan düğmeler bildirilir.
- Servis kodunu (ödeme hariç) ve sohbet uygulamasını model yazar; internete kapalı kutuda kara kutu testlerle sınanır ve onarılır. Testler güvenlik denetimi değildir.
- Dosya işleme uygulamasında sunucu ve sayfa iskeleti, sınav hesaplayıcıda aritmetik hâlâ platformundur.
- Hazır sürümler yalnız `TEMPLATES=on` ile geri gelir.
- Akış diyagramının mantığı ve rapordaki rakamların anlamı yerel modele de denetletilir (model yanılabilir).
- Küçük model (qwen3.5:9b) ölçüldü: 4 istekten 0'ı geçti, belirgin hız kazancı yok; varsayılan büyük model kaldı.

## [Yayınlanmamış] - Oyun ve animasyonları yapay zeka yazıyor (2026-12-01)

- Hazır oyun şablonları varsayılan olarak kapalı (`GAME_TEMPLATES=on` ile açılır); oyun, animasyon, 3B sahne ve temel uygulamaları yerel model yazar (`CRAFT_MODEL` ile seçilir).
- Sayfa gerçek tarayıcıda denenir: kod hatası (satırıyla), boş ekran, tepkisiz düğme, hareket, hesap sonucu, telefon genişliği.
- Oyunlarda model ekran görüntüsüne bakıp görünmeyen oyuncu ya da taşları bildirir.
- Onarım yalnız hatalı satırları değiştirir; "düzelt" ve sonraki değişiklikler de aynı denemeden geçer.
- Rakamlar kaynakta başka konudaki cümlede geçiyorsa belirtilir; resim işlemcide hızlı örneklemeyle çizilir.

## [Yayınlanmamış] - Kalan zayıflıklar (2026-12-01)

- İki tarayıcıdan gerçek zamanlı sohbet, su/genel hatırlatıcı, 3B araba yarışı (three.js) sınanmış şablonlardan.
- Satranç (bilgisayara karşı ya da iki kişi), üç bölümlü şeker patlatma ve engelli parkur koşusu şablonları.
- Düzeltildi: önizleme sayfası kendi stil ve betik dosyalarını yükleyemiyordu.
- Android paketi (deneme imzalı APK) yalıtılmış Docker kutusunda derleniyor.
- Yerel görsel motoru: `scripts/image_server.py` (Stable Diffusion 1.5); ayrı Python'da (`%USERPROFILE%\sd-api` ya da `SD_PYTHON`).
- Basit sayma soruları koddan; "sadece kod" yalnız kod; aylık bütçe tablosu sabit düzenle; kaynakta geçmeyen rakamlar yazılıyor.
- İndirilen ZIP artık `.data` klasörünü (anahtarlar, çalışma verisi) taşımıyor.
- Servislerde ilk hesaptan sonra kayıt kapalı (`REGISTRATION=open` ile açılır).

## [Yayınlanmamış] - Kırma testlerinin düzeltmeleri (2026-12-01)

Ayrıntılar ve her maddenin eski davranışı: `docs/zayiflik-raporu.md`.

### Güvenlik ve komutlar
- Gizli bilgiler GitHub'a, sunucuya, yerel ağa, önizlemeye ve komut çıktısına çıkmıyor; platform yalnız kendi adlarına cevap veriyor.
- Reddedilen, sorulan, alıntılanan ya da bir özellik olarak anlatılan cümle komut çalıştırmıyor; sohbetten proje silinmiyor.
- Renk, süzme, sayfa adı, sayfa listesi, süre sınırı, hangi üreticinin çalışacağı doğru okunuyor; desteklenmeyen dil ve veritabanı açıkça söyleniyor.

### Sayılar ve dosyalar
- Tablo toplamları (200.000 satır, çok sayfalı Excel), fatura toplamları ve ZIP dosya sayısı koddan hesaplanıyor.
- CV yalnız yazılan bilgilerle kuruluyor; var olmayan indirme bağlantısı ve çalıştırılmayan kod belirtiliyor.
- Boş, bozuk ya da güvensiz yüklemeler tek cümleyle cevaplanıyor.

### Üretilen servisler (altı dil)
- Boş, negatif, aşırı büyük, NaN ve biçimsiz tarih reddediliyor; gövde sınırı, zaman aşımı, HEAD/OPTIONS, sayfalama.
- Ödeme: anahtar zorunlu, varsayılan sır yok, tekrar gelen webhook reddediliyor, aynı anahtarla farklı tutar 409, kart verisi kabul edilmiyor.
- Girişli serviste deneme sınırı, çıkış, kayıt sahipliği; "aynı saate iki randevu verilemesin" kuralı uygulanıp sınanıyor.

### Üretim
- Komut satırı programı her seçeneğiyle ve bozuk veri dosyasıyla deneniyor; sayfa içi script hataları yakalanıyor; teslim mesajı hükümle başlıyor.
- Mağaza sepeti/sipariş ekranları ve yılan oyunu platformun sınanmış şablonundan; 3B oyun baştan reddediliyor; yapılamayanlar (gerçek zamanlı ağ, APK, hatırlatma) söyleniyor.

### Belge ve görsel
- Üretilen belgede takip isteği yalnız söylenen yeri değiştiriyor; yüklenen Word'e bölüm ekleniyor; istenen slayt sayısı tutuyor.
- Logo istenen adla ve düzenlemede aynı tasarımla; afiş adı ve saati; sütun grafiği; ölçülü plaka çizimi (SVG/DXF); ER diyagramı.

## [Yayınlanmamış] - Zayıf noktalar (2026-11-30)

### Eklendi
- Go, Java, Rust ve C# servislerinde SQLite.
- Ödeme servisine (Python/Node) sohbetten yeni hesap ve rapor.
- Platformun hesapladığı tarih/miktar süzmeleri ve yazılamayan ekran için hazır kayıt ekranı.
- "Yaptın mı?" sorularına kayıtlardan cevap; serbest söylenen komutu anlama; tek mesajda birden çok komut.
- Docker/Ollama'yı kendisi açma, arka planda süren komut, ağ erişim kodu, ilerleme bildirimi.

### Düzeltildi
- Sohbet modelinin yapmadığı işi yapmış gibi anlatmasına karşı not; soru cümlesinin komut sayılması.
- "koyuver" gibi sözcüklerin renk isteği sanılması.
- 6 sayfadan sonra var olan sayfanın yeniden yazılması; fazla veri türü ve komutların sessizce atılması.
- Eklenen işlev boş cevap verince bağlantının kopması.

## [Yayınlanmamış] - Sohbetten geliştirme (2026-11-30)

### Eklendi
- Sohbetten çalıştırma, durdurma, ağa açma, kayıtlar, yalıtılmış komut, Docker/Ollama durumu ve açma.
- GitHub: commit ve gönderim, gizli depo, bağlanma adımları, isteğe bağlı otomatik gönderim.
- Veritabanı: web panellerine SQLite arka ucu; SQLite/PostgreSQL/MySQL şemaları.
- Önce mimari: onaydan sonra kurulum.
- Sınav net hesaplayıcı (web araştırmalı), dosya işleme uygulamaları, kamera/mikrofon uygulaması.
- CSV için derin analiz: eğilim, anlamlılık testi, ilişki, sıra dışı noktalar, grafik, sınırlar.
- Servislerde sohbetten dil değiştirme, yönetim ve ödeme ekranı, kanıtlanan yeni işlev, eksik alan ekleme.
- Projeyi kendi isteklerle test etme, veritabanı durumu, salt okunur SQL, CI/CD dosyaları ve yerel pipeline.
- GitHub'da depo yalnız açıkça istenince açılır.
- Sohbetten terminal ve Git işi: komut gösterilir, değiştiren komut onaysız çalışmaz.
- SSH ile kendi sunucuna dağıtım.
- Python servisinde MySQL; FastAPI/Flask projelerini ağa açma.
- Uzun sohbette proje ve eski istekler korunur.

### Düzeltildi
- Veritabanlı servis testlerinin SQLite ile koşması ve platform ayar dosyasının depoya girmesi.
- Uzun süren kurulumun "different Context" hatasıyla kesilmesi; "Python ile servis" isteğinin yanlış kurucuya gitmesi.
- Formu çalışmayan sayfanın "sorunsuz" sayılması; veri analizi yorumunun her seferinde atılması.

### Değişti
- Ödeme ve kayıt servisleri modelin yazdığı koddan değil, altı dilde denenmiş iskeletlerden kurulur.
- Projenin altındaki ayrı geliştirme kutusu kaldırıldı.
- Ekranlarda `undefined` yerine tire gösterilir ve denetimde hata sayılır.
- Platform bir boşluğu kendisi doldurursa bunu "Varsayım" diye yazar.

Ayrıntı ve sınırlar: `docs/sohbetten-gelistirme.md`.

## [Yayınlanmamış] - Kod üretimi (2026-11-29/30)

### Eklendi
- **Çok sayfalı uygulamalar:** hazır kabuk ve parçalar; her ekran tarayıcıda denenir ve onarılır.
- **Kısa istekten üretim:** sayfalar araştırılıp planlanır; istekteki süre sınırına uyulur.
- **Geliştir:** gündelik cümlelerle ekran değiştirme, renk ve yeni sayfa; görünür değişiklik yoksa söylenir.
- **Backend:** Python, Node.js, Go, Java, Rust, C#; kara kutu testleriyle Docker içinde doğrulama.
- **Simgeler:** emoji yerine çizgi simge ve sembol; emoji yalnız istenirse.

### Düzeltildi
- Kod yazımında tekrar ve varlık cezaları kapatıldı (kapanış parantezleri atlanıyordu).

Ölçülen yetenekler ve sınırlar: [docs/uretim-yetenekleri.md](docs/uretim-yetenekleri.md).

## [Yayınlanmamış] - v5.0 aşama 9–16

### Eklendi
- **Çok biçimli girdi:** Türkçe harfleri koruyan OCR, sıralı PDF çıkarma, dağınık Excel/CSV, zaman damgalı ses ve video, kaynaklı `inbox`.
- **Araştırma:** web sayfalarındaki modele talimat veren metin modele ulaşmadan çıkarılır.
- **Tutarlılık:** Excel, sunum, PDF ve web panosu aynı sayılarla üretilip bağımsız okunur.
- **Belge ve paket:** README sapma denetimi, tek tıkla başlatma paketi, dışa aktarım denemesi.
- **Yedek ve öğrenme:** `ai-os restore`, kişisel veri temizliği, hatalardan kural ve doğrulanmış kod parçası.
- **Arayüz:** donanım göstergesi, canlı kanıt çekmecesi, tek tıkla geri alma, yarım kalan işler.
- **Dayanıklılık:** `ai-os soak` yakma testi düzeneği.
- **Sertifikasyon:** `prompts/v5/` rol istemleri ve `verify_milestone_16.py`.

## [Yayınlanmamış] - v5.0 aşama 4–8 (2026-11-28)

### Eklendi
- **Küçük model destekleri:** numaralı koşul defteri ve makine denetimleri, dilim dilim kurma, temiz bağlamla onarım, akış bekçisi, başka aileden eleştirmen, iskelet-önce üretim.
- **Sürü yönetimi:** değişmez `spec.json`, salınım kesici, dosya/sembol yazma kirası, koşu ve adım bütçeleri.
- **Zorlama testleri:** çift gönderim, eşzamanlı yazma, ağ arızaları, Türkçe arama, para, sınır değerler, dışa aktarılan dosyalar, saat dilimi, ölçek ve sızıntı.
- **Mimari sağlık:** karmaşıklık sınırları, kopya/ölü kod temizliği, katman kuralları, `axe-core` erişilebilirlik.
- **Çevrimdışı kasa:** CDN bağlantılarının yerel kopyaya çevrilmesi, sıfır-CDN kapısı, satır içi ikonlar, DevDocs tam metin araması.
- **Düzenleme bekçisi:** sayfayı bozan takip düzenlemesi onarılır ya da geri alınır.

### Düzeltildi
- ES `export` temizliği girinti yerine görünmez bir denetim karakteri yazıyordu.
- `<script>` ile aynı satırdaki CDN `import` satırı çevrimdışı denetimden kaçıyordu.

## [2.0.0] - 2026-11-23

### Added
- **Parca 1 (Security & Foundation, `SEC-01..24`, `DEF-01..24`)**:
  - Local auth sessions + RBAC + ownership checks (`master/auth/`, `master/access_control.py`).
  - Encrypted secret store with Fernet (`master/secret_store.py`) and encrypted AES/ZIP backups (`master/backup_manager.py`).
  - Docker container sandbox for untrusted code execution (`master/sandbox/`), log PII/secret sanitizer (`master/log_sanitizer.py`), SSRF/ZIP-bomb guards, OpenAPI auth matrix (`pytest -m security`).
- **Parca 2 (In-Process LLM Gateway, Orchestrator & Modes, `GW-01..20`, `ORC-01..24`, `MODE-01..08`)**:
  - Unified in-process LLM Gateway (`master/gateway/`) replacing LiteLLM with Ollama, distributed agents, and opt-in cloud provider adapters (default disabled, ADR-0001).
  - Eight-stage chat orchestrator (`master/orchestrator/`) with DAG planning, tool registry, SSE v2 streaming, durable jobs, artifact store, and 60 deterministic scenarios.
  - Strict output contracts (`master/prompts/`) for code-only, tutorial, research, presentation, and analytical modes.
- **Parca 3 (RAG, Hallucination Control & ML Ops, `RAG-01..30`, `HAL-01..30`, `ML-01..14`)**:
  - Hybrid FTS5 + vector retrieval (`master/rag/`), Turkish tokenizer, reranker, relevance gating, web search + safe fetch, and `scripts/rag_doctor.py`.
  - Citation enforcement, NLI verification, numeric/SymPy verification, confidence calibration, abstention policy, and eval harness (`eval/` with 300 golden, 150 redteam, 200 retrieval samples).
  - Intent/difficulty classifiers, DPO preference store, adapter registry (`master/ml_ops/`), and honest capability/limitations docs.
- **Parca 4 (Studios: Research, Slides, Docs, Data Science, Media, `RES/PPT/DOC/DS/MM`)**:
  - Multi-step deep research loop (`master/studios/research.py`) with web citations.
  - Quality-gated PPTX/DOCX/XLSX/PDF generation, statistical data-science sandbox, and signed multimodal media pipeline (`master/studios/`).
- **Parca 5 (Software Factory, Game Studio & Domain Engines, `IDE/GAME/DOM`)**:
  - Unified autonomous software factory (`master/factory/`) with plan, scaffold, generate, verify, self-repair, and package stages.
  - Game studio (`master/games/`) with template library and automated playtest verification.
  - Strict no-fabricated-defaults domain engines (`master/domains/`).
- **Parca 6 (Distributed Agents & UX Shell, `DIST-01..22`, `UX-01..28`)**:
  - Versioned agent capability profiles, Thompson/UCB bandit routing, provenance tracking, conflict resolution, chaos test scripts (`scripts/chaos/chaos_scenarios.ps1`), and performance comparison dashboard (`master/distributed/`).
  - XSS sanitizer, i18n, state store, health wizard, artifact/source UX shell (`master/ux_api.py`, `master/static/js/`), PWA manifest/SW, and frontend toolchain (`frontend/package.json`).
- **Parca 7 (Data, Operations & Scrum Process, `DAT-01..15`, `OPS-01..24`, `PROC-01..10`)**:
  - Shared WAL SQLite connection layer (`master/dbconn.py`), versioned migrations (`master/migrate.py`), optional unified DB migration (`master/dbunify.py`), content-addressed blobstore, retention/erasure, FTS5 search, portability, `db_doctor`, scheduled backups, and ERD (`docs/plan-v2/erd.md`).
  - Structured JSON logging with `request_id`, Prometheus `/metrics`, deep `/ready` with runbook links, feature flags, error grouping, deterministic fake Ollama server (`master/fake_ollama.py`), power manager (`master/power_manager.py`), SBOM/quality-gate/load/chaos/demo scripts, 8 ADRs, 8 runbooks, MkDocs config, and Scrum automation scripts.

### Removed
- Removed external `litellm-gateway` container from `docker-compose.yml` in favor of the in-process Python gateway (`master/gateway/`, ADR-0001).

## [1.0.0] - 2026-10-21

### Added
- Sprint 1 baseline: FastAPI Master prototype, Ollama agent registration, requirements decomposition, 4-tab Turkish web UI, Scrum docs, and GitHub CI.
