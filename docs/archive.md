# Yerel arşiv

`archive` komutları Resmî Gazete fihristlerini tek bir SQLite dosyasında toplar. Arşiv varsayılan olarak `~/.resmi-gazete-cli/archive.db` konumundadır; her komutta `--db` ile değiştirilebilir.

## Arşivi doldurma

Son yedi gün:

```bash
rgazete archive sync --days 7
```

Belirli bir aralık:

```bash
rgazete archive backfill --from 2026-11-01 --to 2026-11-18
```

Tamamlanan günler kaydedilir ve sonraki çalıştırmada atlanır; yarıda kalan bir indirme kaldığı yerden sürer. Günleri yeniden çekmek için `--no-resume` ekleyin:

```bash
rgazete archive sync --days 1 --no-resume
```

Arşive başlıklar, kategoriler ve bağlantılar yazılır. Belgelerin tam metni indirilmez; metin saklamak için [SDK](sdk.md#arşive-belge-metni-ekleme) kullanın.

## Çevrimdışı arama

```bash
rgazete search -k "elektronik para" --offline
rgazete search -k "vergi OR harç" -b 01.11.2026 -e 30.11.2026 --offline
```

Arama tam kelime eşleştirir: `vergi`, `vergisi` geçen kaydı bulmaz. Ek almış biçimleri de yakalamak için kelimenin sonuna `*` koyun:

```bash
rgazete search -k "vergi*" --offline
```

Arama SQLite FTS5 ile yapılır ve BM25 sırasıyla döner. Türkçe karakterler eşitlenir: `odeme` araması `ödeme` geçen kayıtları da bulur. `AND`, `OR` ve `NOT` büyük harfle yazılırsa işleç sayılır.

Çevrimdışı aramada `-n` ve `-m` dikkate alınmaz. `-t` için [bilinen sınırlara](troubleshooting.md#çevrimdışı-aramada--t-sonuç-döndürmüyor) bakın.

## Bakım

| Komut | Ne yapar |
| --- | --- |
| `rgazete archive status` | Belge ve sayı adedini, tarih aralığını, şema sürümünü yazar |
| `rgazete archive verify` | SQLite bütünlüğünü ve arama dizinini denetler, sorun varsa `1` ile çıkar |
| `rgazete archive repair` | Arama dizinini belgelerden yeniden kurar |

## Dışa aktarma

```bash
rgazete archive export -o arsiv.jsonl
rgazete archive export -o arsiv.parquet -f parquet
```

JSONL dosyasında her satır bir belgedir. Parquet için `pyarrow` paketini kurun.

## Zamanlanmış güncelleme

Her sabah 08.30'da son üç günü tamamlayan cron satırı:

```text
30 8 * * * rgazete archive sync --days 3
```

cron dar bir `PATH` ile çalışır. Komut bulunamazsa `which rgazete` çıktısındaki tam yolu yazın.
