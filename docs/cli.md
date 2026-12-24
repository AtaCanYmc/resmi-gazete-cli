# CLI komutları

`rgazete`, `resmi-gazete-cli` komutunun kısa adıdır. Alt komut vermeden çalıştırırsanız `daily` çalışır.

| Komut | Ne yapar |
| --- | --- |
| [`today`](#today-ve-daily) | Günün sayısını listeler |
| [`daily`](#today-ve-daily) | Günün veya verilen tarihin sayısını listeler |
| [`issues`](#issues) | Bir tarihteki normal ve mükerrer sayıları arar |
| [`search`](#search) | Resmî Gazete aramasında veya yerel arşivde sorgu yapar |
| [`read`](#read) | Bir belgenin metnini yazdırır |
| [`download`](#download) | Belgenin aslını diske indirir |
| `archive` | Yerel arşivi yönetir, bkz. [Yerel arşiv](archive.md) |
| `watch` | Takip kurallarını yönetir, bkz. [Mevzuat takibi](watch.md) |
| [`doctor`](#doctor-completion-ve-tui) | Kurulumu ve arşivi denetler |
| [`completion`](#doctor-completion-ve-tui) | Kabuk tamamlama satırını üretir |
| [`tui`](#doctor-completion-ve-tui) | Arşiv için tam ekran arayüz açar |

Her komut `--help` kabul eder. Tarihler `GG.AA.YYYY`, `GG/AA/YYYY` veya `YYYY-MM-DD` biçiminde yazılabilir.

## today ve daily

```bash
rgazete today
rgazete today -c "Yönetmelik"
rgazete daily -d 17.11.2026
rgazete daily -d 2026-10-27 -m 1 --json-output
```

| Seçenek | Kısa | Açıklama |
| --- | --- | --- |
| `--date` | `-d` | Gazete tarihi. Verilmezse güncel sayı. Yalnızca `daily`. |
| `--mukerrer` | `-m` | Mükerrer numarası (`1`, `2`). `--date` ile birlikte kullanılır. Yalnızca `daily`. |
| `--category` | `-c` | Bölüm, kategori veya başlıkta geçen metin. |
| `--json-output` | `-j` | Tablo yerine JSON yazar. |

`-c` büyük küçük harfe duyarlı değildir ve Türkçe `İ/i`, `I/ı` ayrımını gözetir. Şapkalı harfleri dönüştürmez: ilân bölümü için `"İlan"` değil `"İlân"` yazın.

Başlıkları `jq` ile almak:

```bash
rgazete today -j | jq -r '.items[].baslik'
```

JSON çıktısının alanları:

```json
{
  "tarih": "24 Aralık 2026",
  "sayi": "33470",
  "mukerrer": false,
  "mukerrer_no": null,
  "status": "SUCCESS",
  "total_count": 1,
  "items": [
    {
      "tarih": "24 Aralık 2026",
      "sayi": "33470",
      "bolum": "YÜRÜTME VE İDARE BÖLÜMÜ",
      "alt_kategori": "YÖNETMELİKLER",
      "kategori": "YÜRÜTME VE İDARE BÖLÜMÜ / YÖNETMELİKLER",
      "baslik": "Planlı Alanlar İmar Yönetmeliğinde Değişiklik Yapılmasına Dair Yönetmelik",
      "link": "https://www.resmigazete.gov.tr/eskiler/2026/12/20261224-2.htm"
    }
  ]
}
```

## issues

```bash
rgazete issues -d 24.12.2026
rgazete issues -d 24.12.2026 --max-mukerrer 2 --json-output
```

| Seçenek | Kısa | Açıklama |
| --- | --- | --- |
| `--date` | `-d` | Zorunlu. Aranacak tarih. |
| `--max-mukerrer` | | Denenecek en yüksek mükerrer numarası. Varsayılan `5`. |
| `--json-output` | `-j` | Sayı özetlerini JSON olarak yazar. |

Çıktıyı yorumlamadan önce [bilinen sınırlara](troubleshooting.md#issues-aynı-sayıyı-birden-çok-kez-listeliyor) bakın.

## search

```bash
rgazete search -k "vergi" -t teblig -b 01.11.2026 -e 15.11.2026
rgazete search -s 33434
rgazete search -k "enerji" -p 2 -l 25 -f json > enerji.json
rgazete search -k "yapay zeka" -f md > yapay-zeka.md
```

| Seçenek | Kısa | Açıklama |
| --- | --- | --- |
| `--kelime` | `-k` | Aranacak kelime veya ifade. |
| `--baslangic` | `-b` | Başlangıç tarihi. |
| `--bitis` | `-e` | Bitiş tarihi. |
| `--sayi` | `-s` | Resmî Gazete sayısı. |
| `--mevzuat-no` | `-n` | Kanun veya karar numarası. |
| `--mevzuat-turu` | `-t` | Tür kısayolu veya kodu, aşağıdaki tabloya bakın. |
| `--mukerrer` | `-m` | `hayir`, `evet` veya mükerrer numarası `1` ile `5` arası. |
| `--page` | `-p` | Sayfa. Varsayılan `1`. |
| `--page-size` | `-l` | Sayfa başına sonuç, `1` ile `100` arası. Varsayılan `10`. |
| `--format` | `-f` | `table`, `json` veya `md`. Varsayılan `table`. |
| `--offline` | | Resmî Gazete yerine [yerel arşivde](archive.md#çevrimdışı-arama) arar. |
| `--db` | | `--offline` için arşiv dosyası. |

Arama sonucundaki `url` çoğunlukla ilgili günün fihristini gösterir. Belgenin kendi bağlantısını almak için o tarihi `daily -d` ile listeleyin.

### Mevzuat türü kısayolları

Türkçe karakterli ve büyük harfli yazımlar da kabul edilir; `TEBLİĞ` ile `teblig` aynıdır. Listede olmayan bir değer, kod olarak doğrudan sunucuya gönderilir.

| Kısayol | Kod |
| --- | --- |
| `kanun`, `kanunlar` | `0010` |
| `anayasa` | `0010.02` |
| `kararname`, `cb-kararname` | `0010.03` |
| `cb-karar`, `cumhurbaskani-karari` | `0010.04` |
| `atama` | `0280` |
| `yonetmelik`, `yonetmelikler` | `0450.01` |
| `genelge`, `genelgeler` | `0490` |
| `teblig`, `tebligler` | `0500` |
| `aym`, `anayasa-mahkemesi` | `0540` |
| `yargitay` | `0550` |
| `danistay` | `0560` |
| `sayistay` | `0610` |

## read

```bash
rgazete read "https://www.resmigazete.gov.tr/eskiler/2026/12/20261224-2.htm"
rgazete read "https://www.resmigazete.gov.tr/eskiler/2026/12/20261224-2.htm" --json-output
```

HTML belgelerde karakter kodlaması otomatik bulunur; eski sayfalardaki `windows-1254` metinler bozulmadan okunur. PDF metni için `pdf` eki gerekir. Ek kurulu değilse komut metin yerine bir yönlendirme yazar ve `0` ile çıkar.

JSON çıktısı `provenance` alanında kaynak adresi, indirme zamanını ve belgenin SHA-256 özetini de verir.

## download

```bash
rgazete download "https://www.resmigazete.gov.tr/eskiler/2026/12/20261224-19.pdf" -o belgeler
```

| Seçenek | Kısa | Açıklama |
| --- | --- | --- |
| `--output-dir` | `-o` | Hedef dizin, yoksa oluşturulur. Varsayılan: bulunduğunuz dizin. |
| `--filename` | | Dosya adı. Verilmezse adresten türetilir. Aynı adlı dosyanın üzerine yazılır. |

## doctor, completion ve tui

```bash
rgazete doctor --json-output
rgazete completion zsh
rgazete tui
```

`tui`, [yerel arşivdeki](archive.md) belgelerde yazdıkça arama yapar; önce arşivi doldurun. `tui` eki gerekir, çıkmak için `q` tuşuna basın.

## Çıkış kodları

| Kod | Anlamı |
| --- | --- |
| `0` | Komut tamamlandı. Sonuç bulunamaması da `0` döner. |
| `1` | Ağ, kaynak, doğrulama veya eksik bağımlılık hatası. |
| `2` | Geçersiz seçenek veya eksik argüman. |

Hata iletileri `stderr` akışına yazılır. `--json-output` veya `-f json` kullandığınızda hata da `stdout` üzerinde JSON olarak gelir:

```json
{
  "error": "Belirtilen tarihte (2026-01-01) yayımlanmış Resmi Gazete sayısı bulunamadı.",
  "status": "NOT_PUBLISHED"
}
```

`status` değerleri [SDK sayfasında](sdk.md#hata-yönetimi) açıklanır.
