# Mevzuat takibi

`watch`, kaydettiğiniz anahtar kelimeleri bir sayının başlık ve kategorilerinde arar. Kurallar arşivle aynı SQLite dosyasında tutulur.

## Kural ekleme

```bash
rgazete watch add "bankacılık"
rgazete watch add "yapay zeka" --name ai --type yönetmelik
rgazete watch list
rgazete watch remove ai
```

`--type`, kategori adında geçen metindir; `yönetmelik`, `tebliğ` veya `cumhurbaşkanı kararları` yazabilirsiniz. Aynı adla eklenen kural öncekinin yerine geçer.

## Hazır paketler

```bash
rgazete watch install banking
```

| Paket | Aranan kelimeler |
| --- | --- |
| `banking` | BDDK, TCMB, MASAK, bankacılık, ödeme hizmetleri, elektronik para |
| `tax` | vergi, KDV, ÖTV, gelir vergisi, kurumlar vergisi, mali |
| `kvkk` | KVKK, kişisel verilerin korunması, kişisel veri, siber güvenlik |
| `legal` | Anayasa Mahkemesi, Yargıtay, Danıştay, kanun, yönetmelik |
| `procurement` | kamu ihale, ihale, artırma, eksiltme |
| `energy` | EPDK, enerji, elektrik piyasası, doğal gaz, lisans |
| `hr` | iş kanunu, SGK, sosyal güvenlik, asgari ücret, çalışma hayatı |
| `tech` | yapay zeka, dijital hizmet, elektronik haberleşme, BTK, teknoloji |

## Kuralları çalıştırma

```bash
rgazete watch run
rgazete watch run -d 24.12.2026
```

Rapor, taranan belge sayısını ve eşleşmeleri JSON olarak yazar. Eşleşen başlıkları almak için:

```bash
rgazete watch run | jq -r '.matches[].document | "\(.baslik)\n\(.url)"'
```

`watch run` bildirim göndermez, yalnızca eşleşmeleri yazar. Telegram, webhook ve e-posta için aşağıdaki SDK örneğini kullanın.

## RSS ve Atom

```bash
rgazete watch feed -o gazete.xml
rgazete watch feed --format atom -d 24.12.2026 -o gazete.atom
```

Besleme o sayının bütün maddelerini içerir; kurallarla süzülmez.

## Bildirim gönderme

`evaluate_and_notify`, eşleşmeleri verdiğiniz kanallara iletir. Aynı kural, belge ve kanal için başarılı gönderim yinelenmez.

```python
import asyncio
import os

from resmi_gazete_cli import (
    ResmiGazeteClient,
    TelegramNotifier,
    WatchStore,
    evaluate_and_notify,
)


async def notify():
    async with ResmiGazeteClient() as client:
        gazette = await client.get_todays_gazette()
    if gazette.error:
        raise SystemExit(gazette.error)

    telegram = TelegramNotifier(
        bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
        chat_id=os.environ["TELEGRAM_CHAT_ID"],
    )
    documents = [item.to_canonical() for item in gazette.items]
    with WatchStore() as store:
        report = await evaluate_and_notify(
            store, documents, notifiers={"telegram": telegram}
        )
    print(f"{report.delivered_count} bildirim gönderildi")


if __name__ == "__main__":
    asyncio.run(notify())
```

| Sınıf | Zorunlu parametreler |
| --- | --- |
| `TelegramNotifier` | `bot_token`, `chat_id` |
| `WebhookNotifier` | `webhook_url` |
| `EmailNotifier` | `smtp_host`, `smtp_port`, `sender`, `recipients` |

Webhook gövdesi `rule`, `matched_keywords`, `text` ve `document` alanlarını taşır. Alıcı servis farklı alanlar bekliyorsa (örneğin Discord `content` ister) araya bir dönüştürücü koyun.

Gönderim geçmişi:

```bash
rgazete watch history --limit 20
```
