# Kurulum

Python 3.10 veya üstü gerekir. Paket [PyPI](https://pypi.org/project/resmi-gazete-cli/) üzerinden dağıtılır.

## Terminal aracı olarak

[uv](https://docs.astral.sh/uv/) veya pipx, aracı kendi sanal ortamına kurar:

```bash
uv tool install resmi-gazete-cli
```

```bash
pipx install resmi-gazete-cli
```

macOS ve Linux'ta Homebrew de kullanılabilir. Bu kurulum MCP bağımlılığını da içerir:

```bash
brew install AtaCanYmc/tap/resmi-gazete-cli
```

## Python projesine

```bash
pip install resmi-gazete-cli
```

## Ek özellikler

Temel paket CLI, SDK, arşiv ve takip komutlarını içerir. Aşağıdakiler isteğe bağlıdır:

| Ek | Kurulum | Ne sağlar |
| --- | --- | --- |
| `mcp` | `pip install "resmi-gazete-cli[mcp]"` | `resmi-gazete-mcp` sunucusu |
| `pdf` | `pip install "resmi-gazete-cli[pdf]"` | PDF belgelerinden metin çıkarma |
| `tui` | `pip install "resmi-gazete-cli[tui]"` | `rgazete tui` arayüzü |
| `all` | `pip install "resmi-gazete-cli[all]"` | Üçü birden |

Cumhurbaşkanı kararlarının çoğu PDF olarak yayımlanır. Bu metinleri okuyacaksanız `pdf` ekini kurun.

Parquet dışa aktarımı ayrıca `pyarrow` ister ve `all` ekine dahil değildir:

```bash
pip install pyarrow
```

uv ile ek seçmek için:

```bash
uv tool install "resmi-gazete-cli[all]"
```

## Docker

`latest` imajı CLI, MCP ve PDF desteğini içerir:

```bash
docker run --rm ghcr.io/atacanymc/resmi-gazete-cli:latest today
```

Arşivi kapsayıcı silindikten sonra da korumak için bir birim bağlayın:

```bash
docker run --rm -v resmi-gazete:/home/rguser/.resmi-gazete-cli ghcr.io/atacanymc/resmi-gazete-cli:latest archive sync --days 7
```

## Kurulumu doğrulama

```bash
rgazete --version
rgazete doctor --json-output
```

`doctor`, kurulu ekleri ve yerel arşivin durumunu bildirir. Arşiv dosyası yoksa boş bir tane oluşturur.

## Kabuk tamamlama

Çıktıyı kabuk yapılandırmanıza ekleyin:

```bash
rgazete completion zsh >> ~/.zshrc
```

```bash
rgazete completion bash >> ~/.bashrc
```

```bash
rgazete completion fish >> ~/.config/fish/config.fish
```

## Kaynak koddan

```bash
git clone https://github.com/AtaCanYmc/resmi-gazete-cli.git
cd resmi-gazete-cli
python3 -m venv .venv
source .venv/bin/activate
make install
make test
```

Windows'ta sanal ortamı `.venv\Scripts\activate` ile etkinleştirin. Katkı kuralları için [CONTRIBUTING.md](../CONTRIBUTING.md) dosyasına bakın.
