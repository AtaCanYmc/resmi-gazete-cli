import codecs
import datetime
import hashlib
import io
import os
import re
from typing import List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .models import DocumentPage
from .normalization import tr_lower

DEFAULT_MAX_PDF_PAGES = 200


def canonicalize_url(url: str) -> str:
    """URL'yi kararlı kimlik üretimi için kanonik (normalize edilmiş) forma dönüştürür."""
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower()
    port = parsed.port
    if (scheme == "https" and port == 443) or (scheme == "http" and port == 80):
        netloc = hostname
    elif port is not None:
        netloc = f"{hostname}:{port}"
    else:
        netloc = hostname

    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    sorted_query = urlencode(sorted(parse_qsl(parsed.query, keep_blank_values=True)))
    return urlunparse((scheme, netloc, path, "", sorted_query, ""))


def compute_document_id(
    *,
    url: Optional[str] = None,
    tarih: Optional[str] = None,
    sayi: Optional[str] = None,
    baslik: Optional[str] = None,
) -> str:
    """
    Aynı belgenin farklı kaynaklardan (daily / search) tekil ve kararlı kimlikle
    eşlenmesi için deterministik 'rg:<16-hex>' kimliği üretir.
    """
    if url and url.strip():
        seed = f"url:{canonicalize_url(url)}"
    else:
        norm_title = re.sub(r"\s+", " ", tr_lower(baslik or "")).strip()
        seed = f"meta:{(tarih or '').strip()}|{(sayi or '').strip()}|{norm_title}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
    return f"rg:{digest}"


def compute_sha256(data: bytes) -> str:
    """Ham bayt içeriğin SHA-256 özetini (hex) hesaplar."""
    return hashlib.sha256(data).hexdigest()


def utc_now_iso() -> str:
    """UTC zaman damgasını ISO-8601 formatında döndürür."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def _normalize_charset_name(charset: str) -> Optional[str]:
    """Charset adını Python codecs tarafından tanınan geçerli bir ada doğrular."""
    cleaned = charset.strip().strip("\"'").lower()
    if not cleaned:
        return None
    try:
        return codecs.lookup(cleaned).name
    except LookupError:
        return None


def detect_html_encoding(
    raw_bytes: bytes,
    content_type_header: Optional[str] = None,
) -> str:
    """
    HTML bayt dizisinin karakter kodlamasını sırasıyla şu kaynaklardan tespit eder:
    1. BOM (UTF-8-SIG, UTF-16-LE/BE)
    2. HTTP Content-Type başlığındaki charset parametresi
    3. HTML ilk 4 KB içindeki <meta charset> / <meta http-equiv="Content-Type">
    4. Geçerli UTF-8 decode denemesi; başarısızsa 'windows-1254' (eski Resmi Gazete HTML)
    """
    if not raw_bytes:
        return "utf-8"

    # 1. BOM kontrolü
    if raw_bytes.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if raw_bytes.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"

    # 2. HTTP Content-Type header
    if content_type_header:
        match = re.search(r"charset\s*=\s*([^\s;\"']+)", content_type_header, re.IGNORECASE)
        if match:
            found = _normalize_charset_name(match.group(1))
            if found:
                return found

    # 3. HTML <meta> etiketi (ilk 4096 bayt)
    head_ascii = raw_bytes[:4096].decode("ascii", errors="ignore")
    meta_charset = re.search(r'<meta[^>]+charset\s*=\s*["\']?([A-Za-z0-9_\-]+)', head_ascii, re.IGNORECASE)
    if meta_charset:
        found = _normalize_charset_name(meta_charset.group(1))
        if found:
            return found

    # 4. UTF-8 geçerlilik testi -> başarısızsa windows-1254
    try:
        raw_bytes.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "windows-1254"


def extract_pdf_pages(
    raw_bytes: bytes,
    max_pages: int = DEFAULT_MAX_PDF_PAGES,
) -> Tuple[List[DocumentPage], Optional[str]]:
    """
    Opsiyonel 'pypdf' kütüphanesi ile PDF içeriğinden sayfa bazlı metin çıkarır.
    Dönüş: (pages, error_or_notice).
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        return [], "pypdf_missing"

    if not raw_bytes:
        return [], "Boş PDF içeriği."

    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
        if reader.is_encrypted:
            return [], "Şifreli PDF dosyası çözümlenemedi."

        total_pages = len(reader.pages)
        limit = min(total_pages, max(1, max_pages))
        pages: List[DocumentPage] = []
        for idx in range(limit):
            text = reader.pages[idx].extract_text() or ""
            pages.append(DocumentPage(page_number=idx + 1, text=text.strip()))
        return pages, None
    except Exception as exc:
        return [], f"PDF ayrıştırma hatası: {exc}"


def sanitize_filename(url: str, fallback_ext: str = ".htm") -> str:
    """URL'den path traversal içermeyen güvenli yerel dosya adı üretir."""
    parsed = urlparse(url)
    base = os.path.basename(parsed.path.rstrip("/"))
    base = re.sub(r"[^A-Za-z0-9._\-]", "_", base)
    base = base.lstrip(".")
    if not base:
        digest = compute_sha256(url.encode("utf-8"))[:12]
        return f"document_{digest}{fallback_ext}"
    return base[:180]
