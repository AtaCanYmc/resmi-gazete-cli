<div align="center">
  <img src="https://raw.githubusercontent.com/AtaCanYmc/resmi-gazete-cli/main/docs/assets/logo.svg" alt="" width="112" height="112" />
  <h1>resmi-gazete-cli</h1>
  <p><strong>Resmî Gazete'yi terminalden, Python'dan ve yapay zekâ ajanlarından okuyun.</strong></p>
  <p>
    <a href="https://pypi.org/project/resmi-gazete-cli/"><img src="https://img.shields.io/pypi/v/resmi-gazete-cli?label=PyPI&color=14213d" alt="PyPI sürümü"></a>
    <a href="https://pypi.org/project/resmi-gazete-cli/"><img src="https://img.shields.io/pypi/pyversions/resmi-gazete-cli?label=Python&color=14213d" alt="Desteklenen Python sürümleri"></a>
    <a href="https://github.com/AtaCanYmc/resmi-gazete-cli/actions/workflows/ci.yml"><img src="https://github.com/AtaCanYmc/resmi-gazete-cli/actions/workflows/ci.yml/badge.svg" alt="CI durumu"></a>
    <a href="https://github.com/AtaCanYmc/resmi-gazete-cli/blob/main/LICENSE"><img src="https://img.shields.io/pypi/l/resmi-gazete-cli?label=Lisans&color=14213d" alt="Apache 2.0 lisansı"></a>
  </p>
  <p>
    <a href="https://atacanymc.github.io/resmi-gazete-cli/"><b>Web sitesi</b></a> |
    <a href="https://atacanymc.github.io/resmi-gazete-cli/docs/">Dokümantasyon</a> |
    <a href="https://atacanymc.github.io/resmi-gazete-cli/docs/mcp.html">MCP kurulumu</a> |
    <a href="https://github.com/AtaCanYmc/resmi-gazete-cli/blob/main/CHANGELOG.md">Değişiklikler</a>
  </p>
</div>

<div align="center">
  <img src="https://raw.githubusercontent.com/AtaCanYmc/resmi-gazete-cli/main/assets/demo.gif" alt="rgazete komutlarının terminal kaydı: günün yönetmelikleri, tebliğ araması ve takip paketi" width="900" />
</div>

## Hemen deneyin

[uv](https://docs.astral.sh/uv/) kuruluysa paketi yüklemeden çalıştırabilirsiniz:

```bash
uvx --from resmi-gazete-cli rgazete today
```

Kalıcı kurulum için birini seçin:

```bash
uv tool install resmi-gazete-cli
pipx install resmi-gazete-cli
brew install AtaCanYmc/tap/resmi-gazete-cli
```

Python 3.10 veya üstü gerekir. PDF okuma, MCP ve TUI ekleri ile Docker imajı [kurulum sayfasında](https://atacanymc.github.io/resmi-gazete-cli/docs/install.html).

## Neler yapabilirsiniz

- **Günün sayısını okuyun.** Maddeleri bölüme göre süzün, belge metnini açın veya aslını indirin.
- **Mevzuat arayın.** Kelime, tarih aralığı, tür ve numarayla sorgulayın; tablo, JSON veya Markdown alın.
- **Çevrimdışı çalışın.** Fihristleri SQLite arşivinde toplayın, Türkçe karakter duyarsız tam metin araması yapın.
- **Konu takip edin.** Hazır sektör paketleriyle eşleşen maddeleri bulun, RSS veya Atom beslemesi üretin.
- **Ajanınıza bağlayın.** Claude, Cursor ve VS Code için altı salt okunur MCP aracı kullanın.

## Terminal

```bash
# Günün yönetmelikleri
rgazete today -c "Yönetmelik"

# Kasım ayındaki vergi tebliğleri
rgazete search -k "vergi" -t teblig -b 01.11.2026 -e 30.11.2026

# Bir yönetmeliğin metni
rgazete read "https://www.resmigazete.gov.tr/eskiler/2026/12/20261224-2.htm"

# Son yedi günü arşivle, çevrimdışı ara
rgazete archive sync --days 7
rgazete search -k "elektrik" --offline

# Bankacılık mevzuatını takip et
rgazete watch install banking
rgazete watch run
```

Bütün seçenekler ve çıkış kodları: [CLI komutları](https://atacanymc.github.io/resmi-gazete-cli/docs/cli.html), [yerel arşiv](https://atacanymc.github.io/resmi-gazete-cli/docs/archive.html), [mevzuat takibi](https://atacanymc.github.io/resmi-gazete-cli/docs/watch.html).

## Yapay zekâ ajanları

Claude Desktop veya Cursor yapılandırmasına ekleyin:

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

Claude Code için tek komut yeterlidir:

```bash
claude mcp add resmi-gazete -- uvx --from "resmi-gazete-cli[mcp,pdf]" resmi-gazete-mcp
```

Sonra sorun: "Bugünkü Resmî Gazete'de vergiyi ilgilendiren maddeleri bul ve özetle." VS Code, Docker ve araç listesi: [MCP sunucusu](https://atacanymc.github.io/resmi-gazete-cli/docs/mcp.html).

## Python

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

Sonuçlar Pydantic v2 modelleridir. Arama, belge okuma ve hata durumları: [Python SDK](https://atacanymc.github.io/resmi-gazete-cli/docs/sdk.html).

## Nasıl çalışır

<div align="center">
  <img src="https://raw.githubusercontent.com/AtaCanYmc/resmi-gazete-cli/main/docs/assets/architecture.svg" alt="Terminal, MCP sunucusu ve Python SDK aynı istemciyi kullanır. İstemci Resmî Gazete'ye bağlanır; sonuçlar yerel arşive ve takip motoruna aktarılabilir." width="860" />
</div>

İstemci yalnızca `resmigazete.gov.tr` ve `mevzuat.gov.tr` adreslerine bağlanır, her yönlendirmeyi yeniden denetler, TLS doğrulamasını açık tutar ve 10 MB'tan büyük yanıtları keser. Ayrıntılar [güvenlik politikasında](https://github.com/AtaCanYmc/resmi-gazete-cli/blob/main/SECURITY.md).

Aracı otomasyona bağlamadan önce [bilinen sınırları](https://atacanymc.github.io/resmi-gazete-cli/docs/troubleshooting.html#bilinen-sınırlar) okuyun.

## Katkı

```bash
git clone https://github.com/AtaCanYmc/resmi-gazete-cli.git
cd resmi-gazete-cli
python3 -m venv .venv
make install
make ci
```

Testler ağ bağlantısı istemez. Süreç için [CONTRIBUTING.md](https://github.com/AtaCanYmc/resmi-gazete-cli/blob/main/CONTRIBUTING.md), planlanan işler için [ROADMAP.md](https://github.com/AtaCanYmc/resmi-gazete-cli/blob/main/ROADMAP.md) dosyasına bakın.

## Lisans ve sorumluluk

[Apache 2.0](https://github.com/AtaCanYmc/resmi-gazete-cli/blob/main/LICENSE) ile lisanslanmıştır. Proje bağımsızdır; Cumhurbaşkanlığı veya Resmî Gazete ile bağı yoktur. Hukuki işlemlerde [resmigazete.gov.tr](https://www.resmigazete.gov.tr) üzerindeki asıl metni esas alın.
