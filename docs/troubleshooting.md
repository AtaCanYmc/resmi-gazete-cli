# Sorun giderme ve bilinen sınırlar

## Sık karşılaşılan durumlar

### MCP sunucusu başlamıyor

`MCP sunucusunu çalıştırmak için opsiyonel 'mcp' bağımlılığı gereklidir` iletisi, temel paketin kurulu olduğunu gösterir. Eki kurun:

```bash
uv tool install --force "resmi-gazete-cli[mcp,pdf]"
```

İstemci komutu bulamıyorsa yapılandırmada `which resmi-gazete-mcp` çıktısındaki tam yolu kullanın.

### PDF metni yerine yönlendirme geliyor

`pdf` eki kurulu değildir. `pip install "resmi-gazete-cli[pdf]"` çalıştırın. Taranmış görüntüden oluşan PDF'lerde metin katmanı yoktur ve sonuç boş döner; araç OCR yapmaz.

### SECURITY_BLOCKED hatası

`read` ve `download` yalnızca `resmigazete.gov.tr`, `mevzuat.gov.tr` ve alt alan adlarını kabul eder. DNS çözümlemesi başarısız olursa veya adres özel bir IP'ye çözülürse de aynı durum döner. İnternet bağlantınızı ve kurumsal DNS ayarlarınızı denetleyin.

### SOURCE_UNAVAILABLE hatası

Kaynak yanıt vermedi veya isteği reddetti. İstemci üç kez yeniden dener. Çok sayıda istek atıyorsanız SDK'da `rate_limit` kullanın.

## Bilinen sınırlar

### issues aynı sayıyı birden çok kez listeliyor

Resmî Gazete, bulunmayan bir mükerrer numarası istendiğinde günün normal sayısını döndürebiliyor. `issues`, `list_gazette_issues` ve `discover_issues` bu yanıtı ayrı bir sayı olarak sayıyor. Gerçek mükerrer sayılarda `mukerrer` alanı `true` olur:

```bash
rgazete issues -d 24.12.2026 -j | jq '[.[] | select(.mukerrer)]'
```

Aynı nedenle `archive sync` raporundaki `issues_saved` ve `documents_saved` değerleri gerçek adetten yüksek çıkabilir. Arşivdeki kayıtlar yinelenmez; doğru sayı `archive status` çıktısındadır.

### Çevrimdışı aramada -t sonuç döndürmüyor

`--offline` ile `-t`, Türkçe karakter içeren kategorilerle eşleşmiyor. Türü anahtar kelime olarak arayın; kategori adları da dizine dahildir:

```bash
rgazete search -k "vergi* AND teblig*" --offline
```

### Kaynak kapalıyken arşivlenen gün atlanıyor

Resmî Gazete'ye ulaşılamadığında `archive sync` o günü tamamlanmış sayabiliyor. Rapordaki `issues_saved` beklenenden düşükse komutu `--no-resume` ile yineleyin.

### doctor ek adlarını göstermiyor

Metin çıktısında eklerin adı görünmüyor. `rgazete doctor --json-output` adları doğru yazar.

## Hata bildirme

[GitHub'da kayıt açın](https://github.com/AtaCanYmc/resmi-gazete-cli/issues/new/choose) ve `rgazete doctor --json-output` çıktısını ekleyin. Çıktı ev dizininizin yolunu içerir, paylaşmadan önce silebilirsiniz. Güvenlik açıklarını herkese açık kayıt yerine [SECURITY.md](../SECURITY.md) dosyasındaki yolla bildirin.
