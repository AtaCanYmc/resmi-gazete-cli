# Katkı Kılavuzu (Contributing Guide)

Bu belge, `resmi-gazete-cli` projesine kod, hata bildirimi veya dokümantasyon katkısında bulunacak geliştiriciler için temel kuralları ve iş akışını açıklar.

---

## 1. Geliştirme Ortamı Kurulumu

Projeyi yerel ortamınızda çalıştırmak ve bağımlılıkları yüklemek için aşağıdaki adımları izleyin:

```bash
# Depoyu klonlayın
git clone https://github.com/AtaCanYmc/resmi-gazete-cli.git
cd resmi-gazete-cli

# Sanal ortam oluşturun ve aktif edin
python3 -m venv .venv
source .venv/bin/activate  # Windows için: .venv\Scripts\activate

# Projeyi düzenlenebilir modda test bağımlılıklarıyla birlikte kurun
pip install --upgrade pip
pip install -e ".[mcp,dev]"
```

---

## 2. Kodlama ve Kalite Standartları

Tüm katkılar aşağıdaki kalite kontrollerinden geçmelidir:

### A. Linter ve Biçimlendirme

Proje `flake8` kurallarına uyar. PR açmadan önce linter kontrolünün sıfır hata ile tamamlandığından emin olun:

```bash
flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics
```

### B. Birim Testler

Eklenen yeni özellikler veya hata düzeltmeleri için `tests/` dizini altına asenkron birim testleri eklenmelidir. Test paketini çalıştırmak için:

```bash
pytest
```

### C. Dokümantasyon

- `docs/` dizinindeki Markdown dosyaları hem GitHub'da hem de web sitesinde yayımlanır.
- `make serve-docs` siteyi derler ve `http://localhost:8000` adresinde açar.
- Testler; örnek `rgazete` komutlarını, Python bloklarını ve iç bağlantıları denetler.

### D. Güvenlik ve Ağ Hijyeni

- Harici HTTPS isteklerinde TLS sertifika doğrulaması (`verify=True`) korunmalıdır.
- Depoya `.env`, kimlik bilgisi veya geçici test çıktıları commit edilmemelidir.

---

## 3. Git İletisi Kuralları (Conventional Commits)

Commit iletileri [Conventional Commits](https://www.conventionalcommits.org/) standardına uygun olmalıdır.

Biçim:
`<tip>(<kapsam>): <kısa ve emir kipiyle açıklama>`

Kullanılan tipler:

- `feat`: Yeni bir kullanıcı özelliği veya API yeteneği.
- `fix`: Bir hata veya güvenlik zafiyeti düzeltmesi.
- `docs`: Yalnızca dokümantasyon değişiklikleri.
- `refactor`: Davranış değiştirmeyen kod iyileştirmeleri.
- `test`: Test ekleme veya mevcut testleri güncelleme.
- `chore`: Bağımlılık, CI veya derleme betiği güncellemeleri.

Örnekler:
`feat(scraper): add parsing logic for daily gazette html`
`fix(client): handle timeout during filter request`

---

## 4. Dal (Branch) İsimlendirme ve Çekme İsteği (PR) Süreci

1. Yeni bir çalışma dalı oluşturun:
   - Özellik için: `feat/kisa-aciklama`
   - Düzeltme için: `fix/kisa-aciklama`
2. Değişikliklerinizi küçük, bağımsız ve mantıksal commit bloklarına bölün.
3. PR açmadan önce yerel ortamınızda testleri ve linter kontrollerini çalıştırın.
4. PR açıklamasında yapılan değişiklikleri ve yerel doğrulama komutlarını belirtin.
