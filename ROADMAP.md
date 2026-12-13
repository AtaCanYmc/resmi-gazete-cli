# Yol Haritası (Roadmap)

Bu belge, `resmi-gazete-cli` projesinin sürüm hedeflerini, teknik kilometre taşlarını ve önceliklendirilmiş özellik backlog'unu içerir.

> **Vizyon:** Türkiye'deki Resmî Gazete verilerini erişilebilir, aranabilir, takip edilebilir ve makine tarafından işlenebilir hâle getiren açık kaynaklı mevzuat altyapısı (*open-source regulatory intelligence toolkit for Türkiye*).

---

## Tamamlanan Sürümler

### v0.1.x (Mevcut: v0.1.3) — Temel İskelet, CLI ve MCP

- [x] Hatchling tabanlı `pyproject.toml` paketleme, CI/CD, Dependabot, Homebrew formülü ve `release-please` otomasyonu.
- [x] `ResmiGazeteClient` asenkron istemcisi, Pydantic veri modelleri (`GazetteItem`, `DailyGazette`, `SearchCriteria`, `SearchResponse`, `GazetteDocument`) ve temel SSRF/boyut koruma modülü.
- [x] Günlük gazete, tarih bazlı sorgulama ve mükerrer sayı HTML ayrıştırması (`BeautifulSoup4` / `lxml`).
- [x] `resmigazete.gov.tr/Home/Filter` arama endpoint entegrasyonu ve mevzuat türü takma adları.
- [x] Click & Rich tabanlı CLI (`daily`, `search`, Tablo/JSON/Markdown çıktıları).
- [x] FastMCP stdio sunucusu (`resmi-gazete-mcp`) ve 4 temel araç (`get_todays_gazette`, `get_gazette_by_date`, `search_gazette`, `get_document_content`).
- [x] Çevrimdışı birim testleri, dokümantasyon ve statik tanıtım sitesi (`site/`).

---

## Planlanan Sürümler

### v0.2.0 — Core Hardening (Çekirdek Sağlamlaştırma) (Tamamlandı)

Mevcut v0.1.3 çekirdeğindeki güvenlik, güvenilirlik, yaşam döngüsü ve dokümantasyon sorunlarının giderilmesi.

- [x] **CORE-01** `[P0]` **Secure redirect transport:** `follow_redirects=False` ile kontrollü yönlendirme; her hop öncesinde URL doğrulama, HTTPS→HTTP downgrade engeli, maksimum redirect limiti ve URL içi kimlik bilgisi reddi.
- [x] **CORE-02** `[P0]` **Streaming response limit:** Tüm HTTP isteklerinin ortak streaming transport katmanına taşınması; açılmış (decompressed) yanıt boyutu ve istek süresi sınırları.
- [x] **CORE-03** `[P0]` **DNS ve SSRF hardening:** Bağlantı seviyesinde DNS çözümleme doğrulaması ve DNS rebinding koruması.
- [x] **CORE-04** `[P0]` **Async client lifecycle:** `ResmiGazeteClient` için `async with` desteği, ortak bağlantı havuzu (keep-alive), idempotent `aclose()`, cancellation handling ve testlerde transport injection.
- [x] **CORE-05** `[P0]` **Strict date validation:** `date.fromisoformat()` ile sıkı ISO/Türkçe tarih doğrulaması, geçersiz tarih aralığı ve mükerrer numarası reddi.
- [x] **CORE-06** `[P0]` **Typed error model:** `SUCCESS`, `NOT_PUBLISHED`, `NOT_FOUND`, `PARTIAL`, `SCHEMA_CHANGED`, `SOURCE_UNAVAILABLE`, `SECURITY_BLOCKED` durumlarını ayıran tipli hata/durum modeli.
- [x] **CORE-07** `[P1]` **Retry / backoff / rate limit:** HTTP 429 (`Retry-After`), 502/503/504 ve timeout için jitter destekli sınırlı exponential backoff; hız sınırlama.
- [x] **CORE-08** `[P0]` **CLI exit codes:** CLI hatalarında anlamlı sıfır olmayan (non-zero) çıkış kodları ve makine-okunur `stdout` / log `stderr` ayrımı.
- [x] **CORE-09** `[P0]` **Executable documentation:** README ve dokümantasyondaki SDK örneklerinin gerçek API ile uyumlu hâle getirilmesi ve CI'da otomatik çalıştırılması.
- [x] **CORE-10** `[P1]` **Optional dependencies:** MCP bağımlılığının çekirdek SDK kurulumundan ayrılması (`optional-dependencies` extras).
- [x] **CORE-11** `[P1]` **Cross-platform CI:** Ubuntu, macOS ve Windows matrisi, kapsamlı coverage raporu, Ruff, statik tip kontrolü ve wheel kurulum smoke testi.
- [x] **CORE-12** `[P0]` **Parser failure detection:** Kaynak HTML/JSON şema değişikliklerinin sessizce boş sonuç döndürmek yerine tespit edilip raporlanması; ortak Türkçe normalizasyon ve mevzuat alias modülü.

---

### v0.3.0 — Document Engine (Belge Motoru) (Tamamlandı)

HTML ve PDF belgelerinin güvenilir şekilde indirilmesi, ayrıştırılması ve kaynak izlenebilirliği.

- [x] **DOC-01** `[P1]` **Canonical document model:** Günlük gazete ve arama sonuçlarını birleştiren ortak belge veri modeli.
- [x] **DOC-02** `[P1]` **Stable document identity:** Aynı belgenin farklı kaynaklardan tekil ve kararlı kimlikle eşlenmesi.
- [x] **DOC-03** `[P1]` **PDF extraction:** PDF indirme, metin çıkarma ve sayfa bazlı referans desteği (opsiyonel bağımlılıklarla, timeout ve bellek limitli).
- [x] **DOC-04** `[P1]` **Encoding detection:** Sabit Windows-1254 yerine HTTP header, BOM ve HTML meta charset tespiti.
- [x] **DOC-05** `[P1]` **Mükerrer issue discovery:** Bir güne ait normal ve tüm mükerrer sayıların otomatik keşfi.
- [x] **DOC-06** `[P1]` **Source provenance:** Her belge için kaynak URL, alınma zamanı ve SHA-256 hash kaydı.
- [x] **DOC-07** `[P1]` **Document download:** Orijinal HTML/PDF belgelerinin yerel diske indirilmesi.
- [x] **DOC-08** `[P1]` **Golden fixture corpus:** Normal, mükerrer, eski HTML, PDF, encoding ve hata senaryolarını kapsayan sabit test korpusu.

---

### v0.4.0 — Persistent Archive (Kalıcı Mevzuat Arşivi) (Tamamlandı)

Kaynak sunucuya anlık bağımlılığı azaltan yerel SQLite arşivi ve Türkçe tam metin arama motoru.

- [x] **DATA-01** `[P1]` **SQLite storage:** WAL modu, atomik yazım ve çift kayıt önleme destekli yerel SQLite deposu.
- [x] **DATA-02** `[P1]` **Schema migrations:** Sürümlenmiş veritabanı şema geçiş altyapısı.
- [x] **DATA-03** `[P1]` **Historical backfill:** Tarih aralığına göre geçmiş sayıların toplu indirilmesi (`archive sync`, `archive backfill`).
- [x] **DATA-04** `[P1]` **Checkpoint recovery:** Kesintiye uğrayan arşivleme işlemlerinin kaldığı yerden devam etmesi (`archive verify`, `archive repair`).
- [x] **DATA-05** `[P1]` **Content snapshots:** Ham ve ayrıştırılmış belge anlık görüntülerinin saklanması.
- [x] **DATA-06** `[P1]` **FTS5 search:** Türkçe karakter normalizasyonlu (`I/İ/ı/i`), Boolean sorgulu ve BM25 sıralamalı SQLite FTS5 tam metin arama.
- [x] **DATA-07** `[P1]` **Offline mode:** Arşiv üzerinden tamamen çevrimdışı sorgulama (`--offline`).
- [x] **DATA-08** `[P2]` **JSONL / Parquet export:** Veri analizi ve dış sistemler için toplu dışa aktarım formatları.

---

### v0.5.0 — Gazette Watch (Otomatik Mevzuat Takibi) (Tamamlandı)

Anahtar kelime, kurum ve mevzuat türüne göre otomatik takip ve bildirim sistemi.

- [x] **WATCH-01** `[P1]` **Watchlist engine:** YAML/CLI tabanlı abonelik tanımlama (`watch add/list/run/history`).
- [x] **WATCH-02** `[P1]` **Scheduler:** `Europe/Istanbul` saat dilimine duyarlı periyodik kontrol zamanlayıcısı.
- [x] **WATCH-03** `[P1]` **Telegram notifications:** Telegram bot bildirimi entegrasyonu.
- [x] **WATCH-04** `[P1]` **Email / webhook:** E-posta, Slack, Discord, Teams, ntfy ve generic webhook bildirim kanalları.
- [x] **WATCH-05** `[P1]` **RSS / Atom feeds:** Günlük ve filtrelenmiş RSS/Atom besleme üretimi.
- [x] **WATCH-06** `[P1]` **Notification deduplication:** Aynı belge için mükerrer bildirim engeli ve başarısız gönderimler için yeniden deneme.
- [x] **WATCH-07** `[P2]` **Sector presets:** Hazır sektörel takip paketleri (ör. `banking`, `tax`, `kvkk`, `energy`, `hr`, `tech`).

---

### v0.6.0 — Developer Experience (Geliştirici Deneyimi) (Tamamlandı)

Gelişmiş CLI, interaktif TUI, MCP v2 ve paket dağıtım kanalları.

- [x] **DX-01** `[P1]` **CLI v2 / `rgazete` alias:** Mevcut `resmi-gazete-cli` korunarak kısa `rgazete` komutu (`today`, `issues`, `read`, `open`, `download`) ve standartlaştırılmış bayraklar (`--quiet`, `--verbose`, `--no-color`, `--format`, `--output`).
- [x] **DX-02** `[P2]` **Textual TUI:** Terminal içi interaktif arama ve belge okuyucu (`rgazete tui`).
- [x] **DX-03** `[P1]` **MCP structured output:** Tipli yapısal çıktılar, sayfalama, yanıt boyutu sınırları ve `readOnlyHint` anotasyonları; genişletilmiş MCP v2 araç seti.
- [x] **DX-04** `[P2]` **MCP resources:** `gazette://issues/...`, `gazette://documents/...` ve `gazette://watchlists/...` kaynak/prompt desteği.
- [x] **DX-05** `[P2]` **Docker / GHCR:** Konteyner imajları ve GHCR dağıtımı.
- [x] **DX-06** `[P2]` **Doctor command:** Ortam, arşiv ve kaynak erişilebilirlik tanı komutu (`rgazete doctor`).
- [x] **DX-07** `[P2]` **Shell completion:** Bash, Zsh ve Fish için otomatik tamamlama desteği.

---

### v0.7.0 — Gazette Explorer (Web Ürünü)

Kurulum gerektirmeden tarayıcı üzerinden kullanılabilen Resmî Gazete gezgini.

- [ ] **WEB-01** `[P1]` **Daily explorer:** Günlük Resmî Gazete özet ve kategori görünümü.
- [ ] **WEB-02** `[P1]` **Historical explorer:** Tarih bazlı geçmiş arşiv ve filtreli arama.
- [ ] **WEB-03** `[P1]` **Document reader:** Tam metin görüntüleme, PDF ve kaynak bağlantıları.
- [ ] **WEB-04** `[P2]` **Data portal:** Tarih bazlı bölümlenmiş (partitioned) JSON/CSV/Parquet snapshot indirme.
- [ ] **WEB-05** `[P2]` **System status:** Veri güncelliği ve kaynak erişilebilirlik durum sayfası.
- [ ] **WEB-06** `[P2]` **SEO / bilingual docs:** Türkçe ve İngilizce dokümantasyon, güvenli web komut üreticisi.

---

### v0.8.0 — Regulatory Intelligence (Mevzuat Zekâsı)

Yapısal belge ayrıştırma, madde bazlı değişiklik analizi ve opsiyonel AI katmanı.

- [ ] **INT-01** `[P2]` **Legal AST:** Bölüm, Madde, Fıkra ve Bent hiyerarşisini çıkaran yapısal belge modeli.
- [ ] **INT-02** `[P2]` **Article-level diff:** Eklenen, kaldırılan veya değişen maddelerin tipli karşılaştırması (`ARTICLE_ADDED`, `ARTICLE_AMENDED`, `REPEALED` vb.).
- [ ] **INT-03** `[P2]` **Institution classification:** Kural ve sözlük tabanlı kurum, sektör ve belge türü sınıflandırması (LLM zorunluluğu olmadan).
- [ ] **INT-04** `[P2]` **Effective date extraction:** Yürürlük tarihlerinin yapısal olarak çıkarılması.
- [ ] **INT-05** `[P2]` **Cross-document references:** Mevzuatlar arası atıf ve ilişki grafiği.
- [ ] **INT-06** `[P3]` **AI summaries with citations:** Kaynak maddeye bağlı, opsiyonel yapay zekâ özet ve etki analizi.
- [ ] **INT-07** `[P2]` **Turkish OCR:** Taranmış PDF belgeleri için opsiyonel Türkçe OCR ve tablo çıkarımı.
- [ ] **INT-08** `[P3]` **Semantic search:** Klasik FTS5 arama motoru üzerine opsiyonel anlamsal arama.

---

### v1.0.0 — Production Release (Kararlı Sürüm)

Uzun vadeli API kararlılığı, güvenlik denetimi ve ekosistem lansmanı.

- [ ] **REL-01** `[P1]` **Public API stability:** Sürümlenmiş ve geriye dönük uyumluluk garantili genel SDK/CLI/MCP arayüzü.
- [ ] **REL-02** `[P1]` **Performance benchmarks:** Arşiv, arama ve ayrıştırma performans kıyaslama testleri.
- [ ] **REL-03** `[P0]` **Security audit:** Kapsamlı güvenlik denetimi, CodeQL, `pip-audit` ve SBOM doğrulaması.
- [ ] **REL-04** `[P1]` **Package provenance:** İmzalı paket çıktıları ve attestation.
- [ ] **REL-05** `[P2]` **Launch and registry distribution:** PyPI, Homebrew, Docker/GHCR, MCP Registry ve açık veri seti dağıtımı.

---

## v1.0.0 Başarı Kriterleri

| Metrik | Hedef |
| --- | --- |
| Çekirdek test kapsamı (coverage) | %90+ |
| Golden corpus metadata doğruluğu | %99+ |
| Bilinen kritik güvenlik açığı | 0 |
| Arşivde sessiz veri kaybı | 0 |
| Cache üzerinden sorgu (p95) | < 100 ms |
| Yerel arama (p95) | < 300 ms |
| Bildirim tekrar oranı | %0 |
| Platform desteği | Linux, macOS, Windows |
| README örnekleri | %100 çalışır (CI doğrulamalı) |
| Kaynak izlenebilirliği | Her belge için URL + SHA-256 |
| LLM zorunluluğu | Yok (tamamen opsiyonel) |

---

## Geliştirme Öncelik Sırası

1. **Güvenilir çekirdek (`v0.2.0`):** Güvenlik, SDK yaşam döngüsü, parser bütünlüğü ve dokümantasyon uyumu.
2. **Belge motoru ve kalıcı arşiv (`v0.3.0` – `v0.4.0`):** PDF desteği, SQLite arşivi ve çevrimdışı Türkçe arama.
3. **Mevzuat takip sistemi (`v0.5.0`):** Watchlist, bildirimler ve RSS/Atom beslemeleri.
4. **Geliştirici deneyimi ve Web Explorer (`v0.6.0` – `v0.7.0`):** `rgazete` CLI v2, TUI, MCP v2 ve tarayıcı gezgini.
5. **Mevzuat zekâsı ve kararlı sürüm (`v0.8.0` – `v1.0.0`):** Legal AST, madde bazlı diff ve v1.0.0 lansmanı.
