import socket
import pytest
import httpx
from click.testing import CliRunner

from resmi_gazete_cli.cli.main import cli
from resmi_gazete_cli.mcp.server import _bound_output
from resmi_gazete_cli.scraper.client import ResmiGazeteClient
from resmi_gazete_cli.scraper.models import FetchStatus, SearchCriteria
from resmi_gazete_cli.scraper.normalization import (
    normalize_iso_date,
    resolve_mevzuat_turu,
    resolve_mukerrer,
    validate_date_range,
    validate_mukerrer,
)
from resmi_gazete_cli.scraper.parser import parse_gazette_html
from resmi_gazete_cli.scraper.security import (
    SSRFError,
    is_safe_url,
    validate_dns_resolution,
    validate_redirect_url,
)


def test_is_safe_url_rejects_credentials_and_malformed_ports():
    """URL içi kimlik bilgisi ve hatalı portların engellenmesi."""
    assert is_safe_url("https://user:pass@resmigazete.gov.tr/fihrist") is False
    assert is_safe_url("https://user@resmigazete.gov.tr/fihrist") is False
    assert is_safe_url("https://resmigazete.gov.tr:abc/fihrist") is False
    assert is_safe_url("https://resmigazete.gov.tr:99999/fihrist") is False


def test_validate_redirect_blocks_https_to_http_downgrade():
    """HTTPS'ten HTTP'ye yönlendirme (downgrade) girişiminin engellenmesi."""
    with pytest.raises(SSRFError, match="downgrade"):
        validate_redirect_url(
            "https://resmigazete.gov.tr/fihrist",
            "http://resmigazete.gov.tr/fihrist",
        )

    # Aynı protokol veya yükseltme izinli
    assert (
        validate_redirect_url("https://resmigazete.gov.tr/a", "/b")
        == "https://resmigazete.gov.tr/b"
    )


def test_validate_dns_resolution_blocks_private_ips():
    """DNS çözümlemesinin özel/yerel IP döndürmesi hâlinde SSRFError fırlatması."""
    def fake_private_resolver(host: str, port: int):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    with pytest.raises(SSRFError, match="özel/yerel IP"):
        validate_dns_resolution("https://resmigazete.gov.tr/", resolver=fake_private_resolver)

    def fake_public_resolver(host: str, port: int):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    validate_dns_resolution("https://resmigazete.gov.tr/", resolver=fake_public_resolver)


@pytest.mark.asyncio
async def test_client_blocks_max_redirects():
    """Maksimum yönlendirme sınırı aşıldığında SECURITY_BLOCKED dönülmesi."""
    transport = httpx.MockTransport(
        lambda req: httpx.Response(302, headers={"location": "/loop"})
    )
    async with ResmiGazeteClient(max_redirects=2, transport=transport) as client:
        gazette = await client.get_todays_gazette()

    assert gazette.status == FetchStatus.SECURITY_BLOCKED
    assert gazette.error is not None
    assert "Maksimum yönlendirme" in gazette.error


@pytest.mark.asyncio
async def test_client_retries_429_and_503_then_succeeds():
    """429 Retry-After ve 503 geçici hatalarında yeniden deneme sonrası başarı."""
    attempts = {"count": 0}
    html_ok = (
        '<div class="tarih">18 Kasım 2026 Tarihli ve 33434 Sayılı Resmî Gazete</div>'
        '<div class="html-content"><div class="fihrist-item"><a href="/a.htm">Karar</a></div></div>'
    )

    def handler(req: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        if attempts["count"] == 2:
            return httpx.Response(503)
        return httpx.Response(200, text=html_ok)

    transport = httpx.MockTransport(handler)
    async with ResmiGazeteClient(max_retries=3, backoff_base=0.0, transport=transport) as client:
        gazette = await client.get_todays_gazette()

    assert attempts["count"] == 3
    assert gazette.status == FetchStatus.SUCCESS
    assert gazette.error is None
    assert len(gazette.items) == 1


@pytest.mark.asyncio
async def test_client_does_not_retry_404():
    """404 yanıtında gereksiz yeniden deneme yapılmaması."""
    attempts = {"count": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with ResmiGazeteClient(max_retries=3, backoff_base=0.0, transport=transport) as client:
        gazette = await client.get_todays_gazette()

    assert attempts["count"] == 1
    assert gazette.status == FetchStatus.NOT_FOUND


@pytest.mark.asyncio
async def test_client_lifecycle_idempotent_aclose():
    """Async context manager bağlantı havuzu ve idempotent aclose() davranışı."""
    transport = httpx.MockTransport(lambda req: httpx.Response(404))
    client = ResmiGazeteClient(max_retries=0, transport=transport)

    async with client as c:
        assert c._client is not None
        assert not c._client.is_closed
        await c.get_todays_gazette()

    assert client._client is None
    # İkinci kez aclose() çağrısı hata vermemeli
    await client.aclose()


def test_strict_date_and_mukerrer_validation():
    """Sıkı ISO/TR tarih, tarih aralığı ve mükerrer doğrulamaları."""
    with pytest.raises(ValueError):
        normalize_iso_date("2026-02-30")
    with pytest.raises(ValueError):
        normalize_iso_date("2026-13-01")
    with pytest.raises(ValueError):
        normalize_iso_date("2026-1-1")
    with pytest.raises(ValueError):
        normalize_iso_date("gecersiz")

    with pytest.raises(ValueError, match="büyük olamaz"):
        validate_date_range("2026-11-20", "2026-11-10")

    assert validate_mukerrer(1) == 1
    with pytest.raises(ValueError):
        validate_mukerrer(0)
    with pytest.raises(ValueError):
        validate_mukerrer(-2)
    with pytest.raises(ValueError):
        validate_mukerrer(True)


@pytest.mark.asyncio
async def test_search_rejects_inverted_date_range_and_invalid_schema():
    """Ters tarih aralığı ve eksik 'data' alanı içeren arama yanıtı doğrulaması."""
    client = ResmiGazeteClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"recordsTotal": 5}))
    )

    bad_range = SearchCriteria(baslangic_tarihi="2026-11-20", bitis_tarihi="2026-11-10")
    resp_range = await client.search(bad_range)
    assert resp_range.status == FetchStatus.INVALID_INPUT
    assert resp_range.error is not None

    bad_schema = SearchCriteria(kelime="vergi")
    resp_schema = await client.search(bad_schema)
    assert resp_schema.status == FetchStatus.SCHEMA_CHANGED
    assert resp_schema.error is not None


def test_parser_schema_change_vs_empty_detection():
    """Parser'ın boş HTML, yayımlanmamış sayı ve şema değişikliğini ayırt etmesi."""
    empty = parse_gazette_html("")
    assert empty.status == FetchStatus.NOT_FOUND

    unpublished = parse_gazette_html('<div class="html-content"></div>')
    assert unpublished.status == FetchStatus.NOT_PUBLISHED

    changed = parse_gazette_html("<html><body><h1>Bakım Çalışması</h1></body></html>")
    assert changed.status == FetchStatus.SCHEMA_CHANGED
    assert changed.error is not None


def test_turkish_alias_resolution_consistency():
    """Türkçe büyük/küçük harf duyarsız mevzuat ve mükerrer takma ad çözümlemesi."""
    assert resolve_mevzuat_turu("TEBLİĞ") == "0500"
    assert resolve_mevzuat_turu("YÖNETMELİK") == "0450.01"
    assert resolve_mevzuat_turu("Kanun") == "0010"
    assert resolve_mukerrer("HAYIR") == "HAYIR"
    assert resolve_mukerrer("2") == "EVET2"


def test_cli_invalid_page_size_exits_nonzero():
    """CLI geçersiz page_size parametresinde temiz hata ve non-zero exit code dönmesi."""
    runner = CliRunner()
    result = runner.invoke(cli, ["search", "-k", "vergi", "-l", "500", "-f", "json"])
    assert result.exit_code == 1
    assert '"status": "INVALID_INPUT"' in result.output


def test_mcp_output_bounding():
    """MCP araç çıktısının üst sınırda kısaltılması."""
    big = "X" * 200
    bounded = _bound_output(big, max_chars=100)
    assert len(bounded) <= 100
    assert "kısaltıldı" in bounded
