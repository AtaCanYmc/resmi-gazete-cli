# Dokümantasyon

`resmi-gazete-cli`, T.C. Resmî Gazete'yi (`resmigazete.gov.tr`) terminalden, Python'dan ve MCP destekleyen yapay zekâ ajanlarından okumak için geliştirilmiş açık kaynaklı bir araçtır. Üç arayüz de aynı `ResmiGazeteClient` istemcisini kullanır; bu yüzden aynı sorgu her yerde aynı veriyi döndürür.

## Nereden başlamalı

| Yapmak istediğiniz | Sayfa |
| --- | --- |
| Paketi kurmak, ek özellikleri seçmek | [Kurulum](install.md) |
| Günün sayısını listelemek, mevzuat aramak | [CLI komutları](cli.md) |
| Sayıları yerelde saklamak, çevrimdışı aramak | [Yerel arşiv](archive.md) |
| Anahtar kelime takip etmek, bildirim göndermek | [Mevzuat takibi](watch.md) |
| Claude, Cursor veya VS Code'a bağlamak | [MCP sunucusu](mcp.md) |
| Kendi Python kodunuzda kullanmak | [Python SDK](sdk.md) |
| Beklenmeyen bir sonucu anlamak | [Sorun giderme ve bilinen sınırlar](troubleshooting.md) |

## İlk komut

Kurulum gerektirmeden denemek için:

```bash
uvx --from resmi-gazete-cli rgazete today
```

Komut, günün sayısındaki maddeleri bölüm, başlık ve bağlantı sütunlarıyla listeler. Yalnızca yönetmelikleri görmek için `-c` ekleyin:

```bash
rgazete today -c "Yönetmelik"
```

`rgazete` ve `resmi-gazete-cli` aynı programdır. Bu sayfalarda kısa olanı kullanılır.

## Mimari

![CLI, MCP sunucusu ve Python SDK aynı istemciyi kullanır; istemci Resmî Gazete'ye bağlanır, sonuçlar yerel arşive ve takip motoruna aktarılabilir](assets/architecture.svg)

| Modül | Sorumluluk |
| --- | --- |
| `resmi_gazete_cli.scraper` | HTTP istemcisi, HTML ve PDF ayrıştırma, Pydantic modelleri, URL güvenlik denetimleri |
| `resmi_gazete_cli.storage` | SQLite arşivi, FTS5 araması, toplu indirme, JSONL ve Parquet dışa aktarımı |
| `resmi_gazete_cli.watch` | Takip kuralları, bildirim kanalları, RSS ve Atom beslemeleri, zamanlayıcı |
| `resmi_gazete_cli.cli` | `rgazete` komutları |
| `resmi_gazete_cli.mcp` | `resmi-gazete-mcp` stdio sunucusu |
| `resmi_gazete_cli.tui` | Yerel arşiv için Textual arayüzü |

## Resmî kaynak uyarısı

Bu proje bağımsızdır; Cumhurbaşkanlığı veya Resmî Gazete ile bağı yoktur. Hukuki işlemlerde [resmigazete.gov.tr](https://www.resmigazete.gov.tr) üzerindeki asıl metni esas alın.
