# MCP sunucusu

`resmi-gazete-mcp`, [Model Context Protocol](https://modelcontextprotocol.io) destekleyen istemcilere Resmî Gazete'yi salt okunur araçlar olarak sunar. Yerel makinenizde stdio üzerinden çalışır; API anahtarı istemez.

## Bağlama

Aşağıdaki yapılandırmalar [uv](https://docs.astral.sh/uv/) kullanır ve sunucuyu ilk çalıştırmada indirir. `[mcp,pdf]` ekleri gereklidir; temel paket MCP bağımlılığını içermez.

### Claude Desktop

Ayarlar içindeki geliştirici bölümünden yapılandırma dosyasını açın:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "resmi-gazete": {
      "command": "uvx",
      "args": ["--from", "resmi-gazete-cli[mcp,pdf]", "resmi-gazete-mcp"]
    }
  }
}
```

Dosyayı kaydedip Claude Desktop'ı yeniden başlatın.

### Claude Code

```bash
claude mcp add resmi-gazete -- uvx --from "resmi-gazete-cli[mcp,pdf]" resmi-gazete-mcp
```

### Cursor

Claude Desktop için verilen JSON'u projenizdeki `.cursor/mcp.json` veya genel `~/.cursor/mcp.json` dosyasına ekleyin.

### VS Code

`.vscode/mcp.json` dosyasında üst anahtar `servers` olur:

```json
{
  "servers": {
    "resmi-gazete": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "resmi-gazete-cli[mcp,pdf]", "resmi-gazete-mcp"]
    }
  }
}
```

### uv kullanmadan

Homebrew ile veya `pip install "resmi-gazete-cli[mcp,pdf]"` ile kurduysanız `command` olarak `resmi-gazete-mcp` yazın. İstemci komutu bulamazsa `which resmi-gazete-mcp` çıktısındaki tam yolu kullanın.

Docker ile `command` değeri `docker`, `args` değeri şudur:

```json
["run", "-i", "--rm", "--entrypoint", "resmi-gazete-mcp", "ghcr.io/atacanymc/resmi-gazete-cli:latest"]
```

## Araçlar

Bütün araçlar metin döndürür. Çıktı 50.000 karakterde kesilir ve kesildiği metnin sonunda belirtilir.

| Araç | Ne döndürür | Parametreler |
| --- | --- | --- |
| `get_todays_gazette` | Günün maddeleri ve bağlantıları | Yok |
| `get_gazette_by_date` | Verilen tarihin maddeleri | `tarih`, `mukerrer` |
| `search_gazette` | Arama sonuçları | Aşağıdaki tabloya bakın |
| `get_document_content` | Belgenin metni | `url` |
| `list_gazette_issues` | O günün sayıları, JSON | `tarih`, `max_mukerrer` |
| `get_archive_status` | Yerel arşivin durumu, JSON | `db_path` |

`mukerrer` araçta tamsayıdır: ikinci mükerrer için `2`.

### search_gazette parametreleri

Hepsi isteğe bağlıdır.

| Parametre | Tür | Açıklama |
| --- | --- | --- |
| `kelime` | `str` | Aranacak kelime veya ifade |
| `baslangic_tarihi`, `bitis_tarihi` | `str` | `GG.AA.YYYY` veya `YYYY-MM-DD` |
| `sayi` | `str` | Resmî Gazete sayısı |
| `mevzuat_sayisi` | `str` | Kanun veya karar numarası |
| `mevzuat_turu` | `str` | [Tür kısayolu veya kodu](cli.md#mevzuat-türü-kısayolları) |
| `mukerrer` | `str` | `hayir`, `evet` veya `1` ile `5` arası |
| `page`, `page_size` | `int` | Varsayılan `1` ve `10`, sayfa boyutu en çok `100` |

## Kaynaklar

| URI | İçerik |
| --- | --- |
| `gazette://issues/{tarih}` | Verilen tarihin sayıları |
| `gazette://archive/status` | Yerel arşivin durumu |
| `gazette://watchlists` | Kayıtlı takip kuralları |

## Tipik bir istek

![Kullanıcı yönetmelik özeti ister; istemci önce get_todays_gazette, sonra get_document_content aracını çağırır ve özeti döndürür](assets/mcp-sequence.svg)

Deneyebileceğiniz istemler:

- "Bugünkü Resmî Gazete'de vergiyi ilgilendiren maddeleri bul ve metinlerini özetle."
- "Kasım 2026'da yayımlanan tebliğler içinde elektronik para geçenleri listele."
- "24.12.2026 tarihli sayıdaki yönetmelik değişikliklerini eski ve yeni hükümleriyle karşılaştır."

## Güvenlik

Araçlar yalnızca `resmigazete.gov.tr` ve `mevzuat.gov.tr` adreslerine istek atar. Modelin ürettiği başka bir adres `SECURITY_BLOCKED` hatasıyla reddedilir. Belge metinleri dış kaynaktır; ajanınıza başka araçlar da verdiyseniz bu metinleri talimat olarak değil veri olarak ele alın. Ayrıntılar [SECURITY.md](../SECURITY.md) dosyasındadır.
