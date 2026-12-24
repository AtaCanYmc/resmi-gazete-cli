# Python SDK

SDK asenkron çalışır, sonuçları Pydantic v2 modelleri olarak döndürür ve bütün genel adları `resmi_gazete_cli` paketinden dışa aktarır.

## İlk istek

```python
import asyncio

from resmi_gazete_cli import ResmiGazeteClient


async def main():
    async with ResmiGazeteClient() as client:
        gazette = await client.get_todays_gazette()

    if gazette.error:
        print(f"{gazette.status.value}: {gazette.error}")
        return

    print(gazette.tarih, gazette.sayi)
    for item in gazette.items:
        print(item.kategori, item.baslik, item.link)


if __name__ == "__main__":
    asyncio.run(main())
```

`async with` bağlantı havuzunu paylaşır ve çıkışta kapatır. İstemciyi bağlam yöneticisi olmadan da kullanabilirsiniz; o durumda her istek kendi bağlantısını açar.

## İstemci ayarları

| Parametre | Varsayılan | Açıklama |
| --- | --- | --- |
| `timeout` | `30` | Saniye cinsinden zaman aşımı |
| `max_retries` | `3` | 429, 502, 503, 504, zaman aşımı ve bağlantı hatalarında yeniden deneme |
| `backoff_base` | `0.5` | Denemeler arası üstel beklemenin tabanı, saniye |
| `rate_limit` | `None` | Saniyedeki en çok istek |
| `max_connections` | `10` | Bağlantı havuzu sınırı |
| `max_response_size` | 10 MB | Daha büyük yanıtlar reddedilir |
| `max_redirects` | `5` | Yönlendirme sınırı |
| `verify` | `True` | TLS doğrulaması. Kapatmayın; özel sertifika için `ssl.SSLContext` verin. |

Toplu işlerde kaynağı yormamak için `rate_limit` verin, örneğin `ResmiGazeteClient(rate_limit=2)`.

## Yöntemler

| Yöntem | Dönüş |
| --- | --- |
| `get_todays_gazette()` | `DailyGazette` |
| `get_gazette_by_date(tarih, mukerrer=None)` | `DailyGazette` |
| `discover_issues(tarih, max_mukerrer=5)` | `list[DailyGazette]` |
| `search(criteria)` | `SearchResponse` |
| `get_document_content(url, extract_pdf=True, max_pdf_pages=200)` | `GazetteDocument` |
| `download_document(url, dest_dir, filename=None)` | `DocumentDownloadResult` |

`tarih`, `datetime.date` veya `GG.AA.YYYY`, `GG/AA/YYYY`, `YYYY-MM-DD` biçiminde metin olabilir.

## Arama

SDK'da `mevzuat_turu` alanı kod bekler; kısayolları `resolve_mevzuat_turu` çevirir.

```python
import asyncio

from resmi_gazete_cli import ResmiGazeteClient, SearchCriteria
from resmi_gazete_cli.scraper.normalization import resolve_mevzuat_turu


async def search_tebligler():
    criteria = SearchCriteria(
        kelime="vergi",
        mevzuat_turu=resolve_mevzuat_turu("tebliğ"),
        baslangic_tarihi="01.11.2026",
        bitis_tarihi="30.11.2026",
        page_size=25,
    )
    async with ResmiGazeteClient() as client:
        response = await client.search(criteria)

    if response.error:
        raise SystemExit(response.error)
    print(f"{response.total_count} kayıt")
    for item in response.results:
        print(item.tarih, item.konu)


if __name__ == "__main__":
    asyncio.run(search_tebligler())
```

## Belge okuma

```python
import asyncio

from resmi_gazete_cli import ResmiGazeteClient

URL = "https://www.resmigazete.gov.tr/eskiler/2026/12/20261224-2.htm"


async def read_document():
    async with ResmiGazeteClient() as client:
        document = await client.get_document_content(URL)

    if document.error:
        raise SystemExit(document.error)
    print(document.icerik[:500])
    print(document.provenance.sha256)


if __name__ == "__main__":
    asyncio.run(read_document())
```

PDF belgelerde metin `document.pages` içinde sayfa sayfa da bulunur. `pdf` eki kurulu değilse `icerik` alanı belge metni yerine kurulum yönlendirmesi taşır ve `provenance` boş kalır.

## Arşive belge metni ekleme

`archive sync` yalnızca fihristi saklar. Metni de aranabilir yapmak için belgeyi `body_text` ile ekleyin:

```python
import asyncio

from resmi_gazete_cli import ArchiveStore, ResmiGazeteClient


async def archive_regulations():
    async with ResmiGazeteClient(rate_limit=2) as client:
        gazette = await client.get_todays_gazette()
        with ArchiveStore() as store:
            for item in gazette.items:
                if "YÖNETMELİK" not in (item.kategori or "") or not item.link:
                    continue
                document = await client.get_document_content(item.link)
                if document.provenance and not document.error:
                    store.upsert_document(
                        item.to_canonical(), body_text=document.icerik
                    )


if __name__ == "__main__":
    asyncio.run(archive_regulations())
```

`sync_archive`, `backfill_archive` ve `ArchiveStore.search_fts` CLI komutlarının SDK karşılıklarıdır.

## Modeller

| Model | Alanlar |
| --- | --- |
| `DailyGazette` | `tarih`, `sayi`, `mukerrer`, `mukerrer_no`, `items`, `status`, `error` |
| `GazetteItem` | `tarih`, `sayi`, `bolum`, `alt_kategori`, `kategori`, `baslik`, `link` |
| `SearchCriteria` | `kelime`, `baslangic_tarihi`, `bitis_tarihi`, `sayi`, `mevzuat_sayisi`, `mukerrer`, `mevzuat_turu`, `kurum_kodu`, `page`, `page_size` |
| `SearchResponse` | `total_count`, `page`, `page_size`, `results`, `status`, `error` |
| `SearchResultItem` | `konu`, `mevzuat_adi`, `resmi_gazete_sayisi`, `kanun_karar_no`, `tarih`, `mukerrer`, `mukerrer_sayisi`, `url` |
| `GazetteDocument` | `url`, `content_type`, `icerik`, `pages`, `provenance`, `status`, `error` |
| `DocumentDownloadResult` | `url`, `saved_path`, `provenance`, `status`, `error` |
| `DocumentProvenance` | `source_url`, `fetched_at`, `sha256`, `content_length`, `encoding`, `content_type` |
| `CanonicalDocument` | `document_id`, `baslik`, `tarih`, `sayi`, `mukerrer`, `mukerrer_no`, `bolum`, `alt_kategori`, `kategori`, `mevzuat_adi`, `kanun_karar_no`, `url`, `source` |

`GazetteItem` ve `SearchResultItem`, `to_canonical()` ile ortak `CanonicalDocument` modeline dönüşür. `document_id` belge adresinden türetilir ve çalıştırmalar arasında değişmez.

## Hata yönetimi

İstemci ağ ve kaynak hatalarında istisna fırlatmaz. Her sonuçta `error` ve `status` alanlarını denetleyin.

| `FetchStatus` | Anlamı |
| --- | --- |
| `SUCCESS` | İstek tamamlandı |
| `NOT_PUBLISHED` | O tarihte sayı bulunamadı |
| `NOT_FOUND` | Kaynak 404 döndürdü |
| `SOURCE_UNAVAILABLE` | Zaman aşımı, bağlantı veya sunucu hatası |
| `SCHEMA_CHANGED` | Yanıt beklenen yapıda değil |
| `SECURITY_BLOCKED` | Adres, yönlendirme veya boyut denetimi isteği durdurdu |
| `INVALID_INPUT` | Tarih veya arama parametresi geçersiz |
| `PARTIAL` | Sonuç eksik ayrıştırıldı |
| `ERROR` | Sınıflandırılamayan hata |

`SearchCriteria` gibi modelleri geçersiz değerle kurmak ise Pydantic `ValidationError` fırlatır; örneğin `page_size=500`.
