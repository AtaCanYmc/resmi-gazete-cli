import re
import pytest
import httpx

from resmi_gazete_cli import __version__
from resmi_gazete_cli.scraper.client import (
    ResmiGazeteClient,
    normalize_iso_date,
    safe_iso_date,
    to_tr_date_format,
)
from resmi_gazete_cli.scraper.models import FetchStatus, SearchCriteria


def test_package_version():
    """Paket sürümünün semver formatında olduğunu doğrular."""
    assert __version__ is not None
    assert re.match(r"^\d+\.\d+\.\d+", __version__)


def test_date_helpers():
    """Tarih dönüştürücü yardımcı fonksiyonların doğrulanması."""
    assert normalize_iso_date("18.11.2026") == "2026-11-18"
    assert normalize_iso_date("2026-11-18") == "2026-11-18"
    assert normalize_iso_date("18/11/2026") == "2026-11-18"

    assert safe_iso_date("") == ""
    assert safe_iso_date("15.11.2026") == "2026-11-15"

    assert to_tr_date_format("") == ""
    assert to_tr_date_format("2026-11-15") == "15.11.2026"
    assert to_tr_date_format("15.11.2026") == "15.11.2026"


def test_client_initialization_default():
    """İstemcinin varsayılan parametrelerle (timeout=30, verify=True, headers) oluşturulması."""
    client = ResmiGazeteClient()
    assert client.verify is True
    assert client.timeout == 30
    assert "User-Agent" in client.headers
    assert "Accept" in client.headers
    assert client.BASE_URL == "https://resmigazete.gov.tr"


def test_client_initialization_custom():
    """İstemcinin özel parametrelerle başlatılabilmesi."""
    client = ResmiGazeteClient(timeout=10, verify=False)
    assert client.verify is False
    assert client.timeout == 10


@pytest.mark.asyncio
async def test_get_todays_gazette_success():
    """Başarılı 200 OK yanıtı durumunda istemcinin işleyişi."""
    html_mock = """
    <div class="row tarih">18 Kasım 2026 Tarihli ve 33434 Sayılı Resmî Gazete</div>
    <div class="html-content">
        <div class="fihrist-item"><a href="/karar.pdf">–– Test Kararı</a></div>
    </div>
    """
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=html_mock))
    async with ResmiGazeteClient(timeout=20, verify=True, transport=transport) as client:
        gazette = await client.get_todays_gazette()

    assert gazette.error is None
    assert gazette.status == FetchStatus.SUCCESS
    assert gazette.tarih == "18 Kasım 2026"
    assert gazette.sayi == "33434"
    assert len(gazette.items) == 1
    assert gazette.items[0].baslik == "Test Kararı"


@pytest.mark.asyncio
async def test_get_gazette_by_date_success():
    """Belirli bir tarihteki gazetenin başarıyla çekilmesi."""
    html_mock = """
    <div class="preview-title">17 Kasım 2026 Tarihli ve 33433 Sayılı Resmî Gazete</div>
    <div class="html-content">
        <div class="fihrist-item"><a href="/karar.htm">–– Adli Tıp Yönetmeliği</a></div>
    </div>
    """
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=html_mock))
    client = ResmiGazeteClient(transport=transport)
    gazette = await client.get_gazette_by_date("17.11.2026")

    assert gazette.error is None
    assert gazette.sayi == "33433"
    assert len(gazette.items) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("header_date, matches", [
    ("17 Kasım 2026", True),
    ("17 KASIM 2026", True),
    ("16 Kasım 2026", False),
    ("17 Ağustos 2026", False),
    ("17 Bilinmeyen 2026", True),
])
async def test_get_gazette_by_date_rejects_other_dates(header_date, matches):
    """Farklı tarihli sayı NOT_PUBLISHED olmalı; çözülemeyen tarih reddedilmemeli."""
    html_mock = (
        f'<div class="tarih">{header_date} Tarihli ve 33433 Sayılı Resmî Gazete</div>'
        '<div class="html-content"><div class="fihrist-item"><a href="/a.htm">Test Kararı</a></div></div>'
    )
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=html_mock))
    async with ResmiGazeteClient(transport=transport) as client:
        gazette = await client.get_gazette_by_date("17.11.2026")

    assert gazette.status == (FetchStatus.SUCCESS if matches else FetchStatus.NOT_PUBLISHED)
    assert len(gazette.items) == (1 if matches else 0)


@pytest.mark.asyncio
async def test_get_gazette_by_date_invalid_format():
    """Geçersiz tarih girildiğinde hata mesajı döndürülmesi."""
    client = ResmiGazeteClient()
    gazette = await client.get_gazette_by_date("gecersiz.tarih.format")
    assert gazette.error is not None
    assert gazette.status == FetchStatus.INVALID_INPUT
    assert "Geçersiz tarih formatı" in gazette.error


@pytest.mark.asyncio
async def test_search_success():
    """search metodunun başarıyla çalışması ve SearchResponse döndürmesi."""
    mock_json = {
        "draw": 1,
        "recordsTotal": 150,
        "recordsFiltered": 1,
        "data": [
            {
                "konu": "Vergi Usul Kanunu Genel Tebliği",
                "mevzuatAdi": "TEBLİĞLER",
                "resmiGazeteSayisi": 33426,
                "kanunKararNo": "597",
                "resmiGazeteTarihiFormatted": "10.11.2026",
                "mukerrer": "HAYIR",
                "mukerrerSayisi": None,
                "url": "/fihrist?tarih=2026-11-10",
            }
        ],
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=mock_json))
    client = ResmiGazeteClient(transport=transport)

    criteria = SearchCriteria(kelime="vergi", page=1, page_size=10)
    resp = await client.search(criteria)

    assert resp.error is None
    assert resp.status == FetchStatus.SUCCESS
    assert resp.total_count == 1
    assert len(resp.results) == 1
    assert resp.results[0].konu == "Vergi Usul Kanunu Genel Tebliği"
    assert resp.results[0].mevzuat_adi == "TEBLİĞLER"
    assert resp.results[0].url == "https://resmigazete.gov.tr/fihrist?tarih=2026-11-10"


@pytest.mark.asyncio
async def test_search_error_handling():
    """search metodunda zaman aşımı ve HTTP hatalarının yakalanması."""
    def raise_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("Timeout")

    transport = httpx.MockTransport(raise_timeout)
    client = ResmiGazeteClient(timeout=5, max_retries=0, transport=transport)

    criteria = SearchCriteria(kelime="test")
    resp = await client.search(criteria)

    assert resp.error is not None
    assert resp.status == FetchStatus.SOURCE_UNAVAILABLE
    assert "zaman aşımına uğradı" in resp.error


@pytest.mark.asyncio
async def test_get_document_content_pdf():
    """Doğrudan PDF olan linklerde bilgi mesajı dönülmesi."""
    client = ResmiGazeteClient()
    doc = await client.get_document_content("https://resmigazete.gov.tr/eskiler/test.pdf")

    assert doc.content_type == "application/pdf"
    assert "Bu doküman doğrudan bir PDF dosyasıdır" in doc.icerik
    assert doc.error is None


@pytest.mark.asyncio
async def test_get_document_content_html_success():
    """HTML dokümanının başarıyla indirilip metin olarak ayrıştırılması."""
    mock_html = b"<html><head><title>Yonetmelik</title></head><body><p>Madde 1- Yonetmelik metni.</p></body></html>"
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=mock_html))
    client = ResmiGazeteClient(transport=transport)

    doc = await client.get_document_content("https://resmigazete.gov.tr/eskiler/test.htm")

    assert doc.error is None
    assert doc.content_type == "text/html"
    assert "Madde 1- Yonetmelik metni." in doc.icerik


@pytest.mark.asyncio
async def test_get_todays_gazette_timeout():
    """Zaman aşımı (TimeoutException) hatasının düzgün yakalanıp modellenmesi."""
    def raise_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("Connection timed out")

    transport = httpx.MockTransport(raise_timeout)
    client = ResmiGazeteClient(timeout=5, max_retries=0, transport=transport)

    gazette = await client.get_todays_gazette()

    assert gazette.error is not None
    assert gazette.status == FetchStatus.SOURCE_UNAVAILABLE
    assert "zaman aşımına uğradı (5s)" in gazette.error


@pytest.mark.asyncio
async def test_get_todays_gazette_404_not_found():
    """404 Not Found durumunun kullanıcı dostu hata mesajına dönüştürülmesi."""
    transport = httpx.MockTransport(lambda req: httpx.Response(404))
    client = ResmiGazeteClient(max_retries=0, transport=transport)

    gazette = await client.get_todays_gazette()

    assert gazette.error is not None
    assert gazette.status == FetchStatus.NOT_FOUND
    assert "404 Not Found" in gazette.error


@pytest.mark.asyncio
async def test_get_todays_gazette_500_server_error():
    """500 Internal Server Error durumunun hata mesajına dönüştürülmesi."""
    transport = httpx.MockTransport(lambda req: httpx.Response(500))
    client = ResmiGazeteClient(max_retries=0, transport=transport)

    gazette = await client.get_todays_gazette()

    assert gazette.error is not None
    assert gazette.status == FetchStatus.SOURCE_UNAVAILABLE
    assert "Sunucu hatası (500)" in gazette.error


@pytest.mark.asyncio
async def test_get_todays_gazette_request_error():
    """Bağlantı ve ağ hatasının (RequestError) yakalanması."""
    def raise_conn(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("DNS resolution failed")

    transport = httpx.MockTransport(raise_conn)
    client = ResmiGazeteClient(max_retries=0, transport=transport)

    gazette = await client.get_todays_gazette()

    assert gazette.error is not None
    assert gazette.status == FetchStatus.SOURCE_UNAVAILABLE
    assert "Bağlantı hatası oluştu" in gazette.error


@pytest.mark.asyncio
async def test_get_todays_gazette_unexpected_exception():
    """Beklenmeyen genel bir istisnanın (Exception) yakalanması."""
    def raise_runtime(req: httpx.Request) -> httpx.Response:
        raise RuntimeError("Memory corruption")

    transport = httpx.MockTransport(raise_runtime)
    client = ResmiGazeteClient(max_retries=0, transport=transport)

    gazette = await client.get_todays_gazette()

    assert gazette.error is not None
    assert gazette.status == FetchStatus.ERROR
    assert "Beklenmeyen bir hata oluştu" in gazette.error
