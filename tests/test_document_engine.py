import codecs
import json
import pathlib
import sys
import types
import pytest
import httpx

from resmi_gazete_cli.scraper.client import ResmiGazeteClient
from resmi_gazete_cli.scraper.documents import (
    canonicalize_url,
    compute_document_id,
    compute_sha256,
    detect_html_encoding,
    extract_pdf_pages,
    sanitize_filename,
)
from resmi_gazete_cli.scraper.models import (
    FetchStatus,
    GazetteItem,
    SearchResultItem,
)
from resmi_gazete_cli.scraper.parser import parse_gazette_html

FIXTURES_DIR = pathlib.Path(__file__).resolve().parent / "fixtures"


def test_canonical_document_identity_matches_across_daily_and_search():
    """Aynı belgenin daily ve search üzerinden birebir aynı document_id üretmesi (DOC-01, DOC-02)."""
    daily_item = GazetteItem(
        tarih="18.11.2026",
        sayi="33434",
        bolum="YÜRÜTME VE İDARE BÖLÜMÜ",
        alt_kategori="TEBLİĞLER",
        kategori="YÜRÜTME VE İDARE BÖLÜMÜ / TEBLİĞLER",
        baslik="Vergi Usul Kanunu Genel Tebliği",
        link="HTTPS://RESMIGAZETE.GOV.TR:443/eskiler/2026/11/20261118-2.htm?b=2&a=1#top",
    )
    search_item = SearchResultItem(
        konu="Vergi Usul Kanunu Genel Tebliği",
        mevzuat_adi="TEBLİĞLER",
        resmi_gazete_sayisi=33434,
        tarih="18.11.2026",
        mukerrer="HAYIR",
        url="https://resmigazete.gov.tr/eskiler/2026/11/20261118-2.htm?a=1&b=2",
    )

    c_daily = daily_item.to_canonical()
    c_search = search_item.to_canonical()

    assert c_daily.document_id.startswith("rg:")
    assert c_daily.document_id == c_search.document_id
    assert c_daily.url == c_search.url == "https://resmigazete.gov.tr/eskiler/2026/11/20261118-2.htm?a=1&b=2"

    # URL olmadan fallback deterministik kimlik
    id1 = compute_document_id(tarih="18.11.2026", sayi="33434", baslik="Örnek   İlan")
    id2 = compute_document_id(tarih="18.11.2026", sayi="33434", baslik="örnek ilan")
    assert id1 == id2
    assert canonicalize_url("http://resmigazete.gov.tr:80/a//b/") == "http://resmigazete.gov.tr/a/b"


def test_detect_html_encoding_edge_cases():
    """BOM, HTTP Content-Type, meta charset, UTF-8 ve Windows-1254 kodlama tespiti (DOC-04)."""
    assert detect_html_encoding(codecs.BOM_UTF8 + "Türkçe".encode("utf-8")) == "utf-8-sig"
    assert detect_html_encoding(codecs.BOM_UTF16_LE + "Türkçe".encode("utf-16-le")) == "utf-16"
    assert (
        detect_html_encoding(b"<p>test</p>", content_type_header="text/html; charset=windows-1254")
        == "cp1254"
    )
    meta_html = b'<html><head><meta charset="windows-1254"></head><body>Test</body></html>'
    assert detect_html_encoding(meta_html) == "cp1254"
    assert detect_html_encoding("Şeker ve İlan".encode("utf-8")) == "utf-8"
    # Geçerli UTF-8 olmayan ham Windows-1254 baytları
    raw_win1254 = "Yönetmelik Şartları ve İlan".encode("windows-1254")
    assert detect_html_encoding(raw_win1254) == "windows-1254"


def test_extract_pdf_pages_with_mocked_pypdf(monkeypatch):
    """PDF sayfa çıkarımı, max_pages sınırı ve şifreli PDF hata yönetimi (DOC-03)."""
    class FakePage:
        def __init__(self, text):
            self._text = text

        def extract_text(self):
            return self._text

    class FakeReader:
        def __init__(self, stream):
            data = stream.read()
            self.is_encrypted = b"ENCRYPTED" in data
            self.pages = [FakePage("Sayfa 1 metni"), FakePage("Sayfa 2 metni"), FakePage("Sayfa 3 metni")]

    fake_mod = types.SimpleNamespace(PdfReader=FakeReader)
    monkeypatch.setitem(sys.modules, "pypdf", fake_mod)

    pages, err = extract_pdf_pages(b"%PDF-1.4 dummy", max_pages=2)
    assert err is None
    assert len(pages) == 2
    assert pages[0].page_number == 1
    assert pages[0].text == "Sayfa 1 metni"
    assert pages[1].page_number == 2

    enc_pages, enc_err = extract_pdf_pages(b"%PDF-1.4 ENCRYPTED")
    assert enc_pages == []
    assert enc_err is not None and "Şifreli" in enc_err


@pytest.mark.asyncio
async def test_get_document_content_html_provenance():
    """HTML belge okumasında provenance (SHA-256, encoding, boyut, UTC zaman) kaydı (DOC-06)."""
    raw_bytes = '<html><head><meta charset="windows-1254"></head><body><p>Şirket İlanı</p></body></html>'.encode(
        "windows-1254"
    )
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=raw_bytes))
    async with ResmiGazeteClient(transport=transport) as client:
        doc = await client.get_document_content("https://resmigazete.gov.tr/eskiler/2026/11/ilan.htm")

    assert doc.status == FetchStatus.SUCCESS
    assert "Şirket İlanı" in doc.icerik
    assert doc.provenance is not None
    assert doc.provenance.sha256 == compute_sha256(raw_bytes)
    assert doc.provenance.content_length == len(raw_bytes)
    assert doc.provenance.encoding == "cp1254"
    assert doc.provenance.fetched_at.endswith("Z")


@pytest.mark.asyncio
async def test_discover_issues_normal_and_mukerrer():
    """Bir güne ait normal ve mükerrer sayıların otomatik keşfi (DOC-05)."""
    normal_html = (FIXTURES_DIR / "daily_normal.html").read_text(encoding="utf-8")
    mukerrer_html = (FIXTURES_DIR / "daily_mukerrer.html").read_text(encoding="utf-8")

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "mukerrer=1" in url:
            return httpx.Response(200, text=mukerrer_html)
        if "mukerrer=" in url:
            return httpx.Response(404)
        return httpx.Response(200, text=normal_html)

    transport = httpx.MockTransport(handler)
    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        issues = await client.discover_issues("18.11.2026", max_mukerrer=3)

    assert len(issues) == 2
    assert issues[0].mukerrer is False
    assert issues[1].mukerrer is True
    assert issues[1].mukerrer_no == "1. Mükerrer"


@pytest.mark.asyncio
async def test_discover_issues_ignores_fallback_and_repeated_issues():
    """Kaynağın bulunmayan mükerrer için döndürdüğü normal veya yinelenen sayı listeye girmemeli."""
    normal_html = (FIXTURES_DIR / "daily_normal.html").read_text(encoding="utf-8")
    mukerrer_html = (FIXTURES_DIR / "daily_mukerrer.html").read_text(encoding="utf-8")

    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=normal_html))
    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        assert len(await client.discover_issues("18.11.2026")) == 1

    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, text=mukerrer_html if "mukerrer=" in str(req.url) else normal_html)
    )
    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        issues = await client.discover_issues("18.11.2026")
    assert [i.mukerrer for i in issues] == [False, True]


@pytest.mark.asyncio
async def test_discover_issues_reports_source_errors():
    """Normal veya mükerrer sayı alınırken oluşan kaynak hatası sonuçtan düşürülmemeli."""
    normal_html = (FIXTURES_DIR / "daily_normal.html").read_text(encoding="utf-8")

    transport = httpx.MockTransport(lambda req: httpx.Response(503))
    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        issues = await client.discover_issues("18.11.2026")
    assert [i.status for i in issues] == [FetchStatus.SOURCE_UNAVAILABLE]

    transport = httpx.MockTransport(
        lambda req: httpx.Response(503) if "mukerrer=" in str(req.url) else httpx.Response(200, text=normal_html)
    )
    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        issues = await client.discover_issues("18.11.2026")
    assert [i.status for i in issues] == [FetchStatus.SUCCESS, FetchStatus.SOURCE_UNAVAILABLE]


@pytest.mark.asyncio
async def test_download_document_atomic_and_safe(tmp_path):
    """Belgenin atomik indirilmesi, SHA-256 doğrulaması ve path traversal koruması (DOC-07)."""
    payload = b"<html><body>Resmi Gazete Belgesi</body></html>"
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=payload))
    async with ResmiGazeteClient(transport=transport) as client:
        res = await client.download_document(
            "https://resmigazete.gov.tr/eskiler/2026/11/20261118-1.htm",
            tmp_path,
            filename="../../evil.htm",
        )

    assert res.status == FetchStatus.SUCCESS
    assert res.saved_path is not None
    saved = pathlib.Path(res.saved_path)
    assert saved.parent == tmp_path.resolve()
    assert saved.name == "evil.htm"
    assert saved.read_bytes() == payload
    assert res.provenance is not None
    assert res.provenance.sha256 == compute_sha256(payload)
    assert sanitize_filename("https://resmigazete.gov.tr/") .startswith("document_")

    # SSRF URL indirmesi engellenmeli
    async with ResmiGazeteClient(transport=transport) as client:
        blocked = await client.download_document("http://127.0.0.1/secret.pdf", tmp_path)
    assert blocked.status == FetchStatus.SECURITY_BLOCKED
    assert blocked.saved_path is None


def test_golden_fixture_corpus():
    """Golden fixture korpusundaki tüm belgelerin beklenen metadata ile ayrıştırılması (DOC-08)."""
    manifest = json.loads((FIXTURES_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["fixtures"]) >= 2

    for entry in manifest["fixtures"]:
        raw = (FIXTURES_DIR / entry["file"]).read_text(encoding="utf-8")
        if entry["kind"] == "daily":
            parsed = parse_gazette_html(raw)
            assert parsed.status.value == entry["expected_status"]
            assert parsed.tarih == entry["expected_tarih"]
            assert parsed.sayi == entry["expected_sayi"]
            assert parsed.mukerrer is entry["expected_mukerrer"]
            assert len(parsed.items) == entry["expected_item_count"]
