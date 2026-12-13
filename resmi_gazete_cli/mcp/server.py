from typing import Optional

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:
    try:
        from mcp.server.fastmcp import FastMCP as MCPServer
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "MCP sunucusunu çalıştırmak için opsiyonel 'mcp' bağımlılığı gereklidir. "
            "Kurulum: pip install 'resmi-gazete-cli[mcp]'"
        ) from exc

from resmi_gazete_cli.scraper.client import ResmiGazeteClient
from resmi_gazete_cli.scraper.models import SearchCriteria
from resmi_gazete_cli.scraper.normalization import (
    MEVZUAT_ALIASES,
    resolve_mevzuat_turu,
    resolve_mukerrer,
)

mcp = MCPServer("Resmi Gazete MCP Sunucusu")

MAX_MCP_OUTPUT_CHARS = 50_000


def _bound_output(text: str, max_chars: int = MAX_MCP_OUTPUT_CHARS) -> str:
    """MCP araç çıktısını maksimum karakter sınırına göre kırpar."""
    if len(text) <= max_chars:
        return text
    suffix = f"\n\n[Çıktı {max_chars} karakter sınırında kısaltıldı.]"
    return text[: max_chars - len(suffix)] + suffix


def _readonly_tool():
    """Kurulu MCP sürümü destekliyorsa readOnlyHint anotasyonu ile tool kaydeder."""
    try:
        return mcp.tool(annotations={"readOnlyHint": True})
    except TypeError:  # pragma: no cover
        return mcp.tool()


@_readonly_tool()
async def get_todays_gazette() -> str:
    """
    Günün yayımlanan Resmi Gazete karar, yönetmelik, tebliğ ve ilanlarını çeker.
    Dönen metin; tarih, sayı, bölümler ve maddelerin başlıkları ile bağlantılarını içerir.
    """
    async with ResmiGazeteClient() as client:
        gazette = await client.get_todays_gazette()

    if gazette.error:
        return f"Hata [{gazette.status.value}]: {gazette.error}"

    lines = [f"# {gazette.tarih or 'Güncel'} Tarihli ve {gazette.sayi or '-'} Sayılı Resmî Gazete\n"]
    if gazette.mukerrer:
        lines.append(f"**Durum:** {gazette.mukerrer_no or 'Mükerrer Sayı'}\n")

    for idx, item in enumerate(gazette.items, 1):
        cat = f"[{item.kategori}] " if item.kategori else ""
        link = f" (Link: {item.link})" if item.link else ""
        lines.append(f"{idx}. {cat}{item.baslik}{link}")

    return _bound_output("\n".join(lines))


@_readonly_tool()
async def get_gazette_by_date(
    tarih: str,
    mukerrer: Optional[int] = None,
) -> str:
    """
    Belirli bir tarihteki Resmi Gazete içeriklerini çeker.
    tarih: GG.AA.YYYY veya YYYY-MM-DD
    mukerrer: Mükerrer sayısı (varsa, örn: 1 veya 2)
    """
    async with ResmiGazeteClient() as client:
        gazette = await client.get_gazette_by_date(tarih, mukerrer=mukerrer)

    if gazette.error:
        return f"Hata [{gazette.status.value}]: {gazette.error}"

    lines = [f"# {gazette.tarih or tarih} Tarihli ve {gazette.sayi or '-'} Sayılı Resmî Gazete\n"]
    if gazette.mukerrer:
        lines.append(f"**Durum:** {gazette.mukerrer_no or 'Mükerrer Sayı'}\n")

    for idx, item in enumerate(gazette.items, 1):
        cat = f"[{item.kategori}] " if item.kategori else ""
        link = f" (Link: {item.link})" if item.link else ""
        lines.append(f"{idx}. {cat}{item.baslik}{link}")

    return _bound_output("\n".join(lines))


@_readonly_tool()
async def search_gazette(
    kelime: str = "",
    baslangic_tarihi: str = "",
    bitis_tarihi: str = "",
    sayi: str = "",
    mevzuat_sayisi: str = "",
    mevzuat_turu: str = "",
    mukerrer: str = "",
    page: int = 1,
    page_size: int = 10,
) -> str:
    """
    Resmi Gazete arama sisteminde (/Home/Filter) detaylı filtreleme yapar.
    kelime: Aranacak kelime veya kelime öbeği
    baslangic_tarihi: Başlangıç Tarihi (GG.AA.YYYY veya YYYY-MM-DD)
    bitis_tarihi: Bitiş Tarihi (GG.AA.YYYY veya YYYY-MM-DD)
    sayi: Resmi Gazete sayısı
    mevzuat_sayisi: Kanun veya Karar numarası
    mevzuat_turu: Mevzuat türü kodu veya takma adı (kanun, teblig, yonetmelik vb.)
    mukerrer: Mükerrer durumu ('', 'HAYIR', 'EVET', '1', '2')
    """
    resolved_tur = resolve_mevzuat_turu(mevzuat_turu)
    resolved_mukerrer = resolve_mukerrer(mukerrer)
    criteria = SearchCriteria(
        kelime=kelime,
        baslangic_tarihi=baslangic_tarihi,
        bitis_tarihi=bitis_tarihi,
        sayi=sayi,
        mevzuat_sayisi=mevzuat_sayisi,
        mevzuat_turu=resolved_tur,
        mukerrer=resolved_mukerrer,
        page=page,
        page_size=page_size,
    )

    async with ResmiGazeteClient() as client:
        response = await client.search(criteria)

    if response.error:
        return f"Arama Hatası [{response.status.value}]: {response.error}"

    lines = [f"# Resmi Gazete Arama Sonuçları (Toplam: {response.total_count}, Sayfa: {response.page})\n"]
    if not response.results:
        lines.append("Arama kriterlerine uygun sonuç bulunamadı.")
        return "\n".join(lines)

    start_idx = (response.page - 1) * response.page_size
    for idx, item in enumerate(response.results, start=start_idx + 1):
        tarih = f"[{item.tarih}]" if item.tarih else ""
        sayi_str = f"(Sayı: {item.resmi_gazete_sayisi})" if item.resmi_gazete_sayisi else ""
        tur = f"({item.mevzuat_adi})" if item.mevzuat_adi else ""
        no_str = f"No: {item.kanun_karar_no}" if item.kanun_karar_no else ""
        link_str = f"Link: {item.url}" if item.url else ""

        meta = " - ".join([p for p in [tarih, sayi_str, tur, no_str] if p])
        lines.append(f"{idx}. {meta}\n   {item.konu}\n   {link_str}")

    return _bound_output("\n".join(lines))


@_readonly_tool()
async def get_document_content(url: str) -> str:
    """
    Resmi Gazete karar veya yönetmelik dokümanının metin içeriğini çeker.
    url: Dokümanın bağlantı adresi (HTM veya PDF)
    """
    async with ResmiGazeteClient() as client:
        doc = await client.get_document_content(url)

    if doc.error:
        return f"Doküman Hatası [{doc.status.value}]: {doc.error}"

    header = f"# Doküman İçeriği: {doc.url}\nTür: {doc.content_type}\n\n"
    return _bound_output(header + doc.icerik)


def main():
    mcp.run()


__all__ = [
    "mcp",
    "MEVZUAT_ALIASES",
    "MAX_MCP_OUTPUT_CHARS",
    "get_todays_gazette",
    "get_gazette_by_date",
    "search_gazette",
    "get_document_content",
    "main",
]

if __name__ == "__main__":
    main()
