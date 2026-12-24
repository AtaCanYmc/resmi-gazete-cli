import asyncio
import datetime
import json
import logging
import os
import pathlib
import random
import ssl
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import httpx

from .documents import (
    DEFAULT_MAX_PDF_PAGES,
    compute_sha256,
    detect_html_encoding,
    extract_pdf_pages,
    sanitize_filename,
    utc_now_iso,
)
from .models import (
    DailyGazette,
    DocumentDownloadResult,
    DocumentProvenance,
    FetchStatus,
    GazetteDocument,
    SearchCriteria,
    SearchResponse,
    SearchResultItem,
)
from .normalization import (
    normalize_iso_date,
    parse_tr_long_date,
    safe_iso_date,
    to_tr_date_format,
    validate_date_range,
    validate_mukerrer,
)
from .parser import parse_gazette_html
from .security import (
    MAX_REDIRECTS,
    MAX_RESPONSE_SIZE,
    ResponseTooLargeError,
    SSRFError,
    safe_read_response,
    validate_dns_resolution,
    validate_redirect_url,
    validate_target_url,
)

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = {429, 502, 503, 504}
REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}


def check_response_size(response: httpx.Response, max_size: int = MAX_RESPONSE_SIZE) -> None:
    """HTTP yanıtının bellek taşması sınırını aşıp aşmadığını denetler."""
    content_length = response.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > max_size:
        raise ResponseTooLargeError(
            f"Sunucu yanıt boyutu ({int(content_length)} bayt) izin verilen sınırı ({max_size} bayt) aşıyor."
        )
    if len(response.content) > max_size:
        raise ResponseTooLargeError(
            f"İndirilen veri boyutu izin verilen sınırı ({max_size} bayt) aştı."
        )


def build_filter_payload(criteria: SearchCriteria) -> Dict[str, Any]:
    """DataTables POST isteği için JSON gövdesini oluşturur ve tarih aralığını doğrular."""
    start_offset = (criteria.page - 1) * criteria.page_size
    baslangic_iso = safe_iso_date(criteria.baslangic_tarihi)
    bitis_iso = safe_iso_date(criteria.bitis_tarihi)
    validate_date_range(baslangic_iso, bitis_iso)

    return {
        "draw": criteria.page,
        "start": start_offset,
        "length": criteria.page_size,
        "columns": [],
        "order": [],
        "search": {"value": "", "regex": False},
        "parameters": {
            "searchtype": "1",
            "genelaranacakkelime": criteria.kelime or "",
            "genelbaslangictarihi": baslangic_iso,
            "genelbitistarihi": bitis_iso,
            "genelsayi": str(criteria.sayi or ""),
            "genelmevzuatsayisi": str(criteria.mevzuat_sayisi or ""),
            "genelmukerrer": str(criteria.mukerrer or ""),
            "genelmevzuatturu": str(criteria.mevzuat_turu or ""),
            "genelkurumkodu": str(criteria.kurum_kodu or ""),
        },
    }


def parse_search_items(raw_items: List[Dict[str, Any]], base_url: str) -> List[SearchResultItem]:
    """Sunucudan dönen ham JSON listesini SearchResultItem modellerine dönüştürür."""
    results = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        item_url = item.get("url")
        full_url = urljoin(base_url, item_url) if item_url else None
        tarih_display = item.get("resmiGazeteTarihiFormatted") or item.get("resmiGazeteTarihi")

        results.append(SearchResultItem(
            konu=item.get("konu") or "",
            mevzuat_adi=item.get("mevzuatAdi"),
            resmi_gazete_sayisi=item.get("resmiGazeteSayisi"),
            kanun_karar_no=item.get("kanunKararNo"),
            tarih=tarih_display,
            mukerrer=item.get("mukerrer"),
            mukerrer_sayisi=item.get("mukerrerSayisi"),
            url=full_url,
        ))
    return results


def _build_search_headers(base_headers: Dict[str, str], base_url: str) -> Dict[str, str]:
    """Arama istekleri için gerekli özel HTTP başlıklarını hazırlar."""
    headers = dict(base_headers)
    headers.update({
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "X-Requested-With": "XMLHttpRequest",
        "Origin": base_url,
        "Referer": f"{base_url}/",
    })
    return headers


def _parse_retry_after(header_val: Optional[str], max_delay: float = 10.0) -> Optional[float]:
    """Retry-After başlığını saniye cinsinden sınırlı gecikmeye çevirir."""
    if not header_val:
        return None
    try:
        delay = float(header_val.strip())
        if delay >= 0:
            return min(delay, max_delay)
    except ValueError:
        return None
    return None


def _handle_search_error(e: Exception, timeout: int) -> SearchResponse:
    """Arama işlemi istisnalarını uygun SearchResponse hatasına dönüştürür."""
    if isinstance(e, SSRFError):
        logger.warning(f"Arama SSRF engellendi: {e}")
        return SearchResponse(status=FetchStatus.SECURITY_BLOCKED, error=f"Güvenlik hatası: {e}")
    if isinstance(e, ResponseTooLargeError):
        logger.warning(f"Arama aşırı büyük yanıt engellendi: {e}")
        return SearchResponse(
            status=FetchStatus.SECURITY_BLOCKED,
            error=f"Güvenlik hatası: Yanıt boyutu sınırı aşıldı ({e})",
        )
    if isinstance(e, httpx.TimeoutException):
        logger.error(f"Arama zaman aşımı: {e}")
        return SearchResponse(
            status=FetchStatus.SOURCE_UNAVAILABLE,
            error=f"Arama isteği zaman aşımına uğradı ({timeout}s): {str(e)}",
        )
    if isinstance(e, httpx.HTTPStatusError):
        logger.error(f"Arama HTTP hatası ({e.response.status_code}): {e}")
        status = FetchStatus.NOT_FOUND if e.response.status_code == 404 else FetchStatus.SOURCE_UNAVAILABLE
        return SearchResponse(
            status=status,
            error=f"Arama sunucu hatası ({e.response.status_code}): {str(e)}",
        )
    if isinstance(e, httpx.RequestError):
        logger.error(f"Arama bağlantı hatası: {e}")
        return SearchResponse(
            status=FetchStatus.SOURCE_UNAVAILABLE,
            error=f"Arama bağlantı hatası: {str(e)}",
        )
    logger.error(f"Arama beklenmeyen hata: {e}")
    return SearchResponse(
        status=FetchStatus.ERROR,
        error=f"Arama sırasında beklenmeyen bir hata oluştu: {str(e)}",
    )


def _handle_document_error(e: Exception, target_url: str, timeout: int) -> GazetteDocument:
    """Doküman indirme istisnalarını uygun GazetteDocument hatasına dönüştürür."""
    if isinstance(e, SSRFError):
        logger.warning(f"Doküman yönlendirme SSRF engellendi: {e}")
        return GazetteDocument(
            url=target_url,
            status=FetchStatus.SECURITY_BLOCKED,
            error=f"Güvenlik hatası: Yönlendirme güvenli olmayan bir hedefe yapıldı ({e})",
        )
    if isinstance(e, ResponseTooLargeError):
        logger.warning(f"Doküman boyutu sınırı aşıldı: {e}")
        return GazetteDocument(
            url=target_url,
            status=FetchStatus.SECURITY_BLOCKED,
            error=f"Güvenlik hatası: Doküman boyutu izin verilen sınırı aştı ({e})",
        )
    if isinstance(e, httpx.TimeoutException):
        logger.error(f"Doküman zaman aşımı: {e}")
        return GazetteDocument(
            url=target_url,
            status=FetchStatus.SOURCE_UNAVAILABLE,
            error=f"Doküman indirme zaman aşımına uğradı ({timeout}s): {str(e)}",
        )
    if isinstance(e, httpx.HTTPStatusError):
        logger.error(f"Doküman HTTP hatası ({e.response.status_code}): {e}")
        status = FetchStatus.NOT_FOUND if e.response.status_code == 404 else FetchStatus.SOURCE_UNAVAILABLE
        return GazetteDocument(
            url=target_url,
            status=status,
            error=f"Doküman bulunamadı ({e.response.status_code}): {str(e)}",
        )
    logger.error(f"Doküman okuma hatası: {e}")
    return GazetteDocument(
        url=target_url,
        status=FetchStatus.ERROR,
        error=f"Doküman okunurken bir hata oluştu: {str(e)}",
    )


def _clean_document_html(
    html_content: bytes,
    content_type_header: Optional[str] = None,
) -> Tuple[str, str]:
    """HTML belgesini tespit edilen kodlama ile çözer, script/style ayıklar ve (metin, encoding) döner."""
    encoding = detect_html_encoding(html_content, content_type_header=content_type_header)
    decoded = html_content.decode(encoding, errors="replace")
    soup = BeautifulSoup(decoded, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True), encoding


class ResmiGazeteClient:
    """T.C. Resmi Gazete (resmigazete.gov.tr) için güvenli ve yeniden kullanılabilir HTTP istemcisi."""

    BASE_URL = "https://resmigazete.gov.tr"
    FILTER_ENDPOINT = f"{BASE_URL}/Home/Filter"

    def __init__(
        self,
        timeout: int = 30,
        verify: Union[bool, str, ssl.SSLContext] = True,
        max_response_size: int = MAX_RESPONSE_SIZE,
        max_redirects: int = MAX_REDIRECTS,
        max_retries: int = 3,
        backoff_base: float = 0.5,
        max_connections: int = 10,
        rate_limit: Optional[float] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        dns_check: Optional[bool] = None,
        dns_resolver: Optional[Callable[[str, int], List[Tuple]]] = None,
    ):
        self.timeout = timeout
        self.verify = verify
        self.max_response_size = max_response_size
        self.max_redirects = max_redirects
        self.max_retries = max(0, max_retries)
        self.backoff_base = max(0.0, backoff_base)
        self.max_connections = max(1, max_connections)
        self.rate_limit = rate_limit
        self._transport = transport
        # Özel test transport'u enjekte edildiğinde ağ bağımsızlığı için DNS kontrolü varsayılan kapalıdır
        self.dns_check = (transport is None) if dns_check is None else dns_check
        self._dns_resolver = dns_resolver
        self._client: Optional[httpx.AsyncClient] = None
        self._rate_lock = asyncio.Lock()
        self._last_request_ts: float = 0.0
        self.headers: Dict[str, str] = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Connection": "keep-alive",
        }

    def _build_httpx_client(self) -> httpx.AsyncClient:
        """Paylaşımlı veya tekil kullanım için güvenli httpx.AsyncClient oluşturur."""
        kwargs: Dict[str, Any] = {
            "timeout": self.timeout,
            "headers": self.headers,
            "verify": self.verify,
            "follow_redirects": False,
            "limits": httpx.Limits(max_connections=self.max_connections),
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)

    async def __aenter__(self) -> "ResmiGazeteClient":
        if self._client is None or self._client.is_closed:
            self._client = self._build_httpx_client()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Açık HTTP bağlantı havuzunu idempotent şekilde kapatır."""
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def _throttle(self) -> None:
        """İsteğe bağlı hız sınırını (istek/saniye) uygular."""
        if not self.rate_limit or self.rate_limit <= 0:
            return
        min_interval = 1.0 / self.rate_limit
        async with self._rate_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_ts
            if self._last_request_ts > 0 and elapsed < min_interval:
                await asyncio.sleep(min_interval - elapsed)
            self._last_request_ts = time.monotonic()

    async def _send_with_client(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, bytes, httpx.Headers]:
        """
        Tek bir HTTP isteğini kontrollü yönlendirme, akış boyut sınırı ve sınırlı
        yeniden deneme (retry/backoff) ile yürütür.
        """
        current_url = validate_target_url(url)
        current_method = method.upper()
        current_json = json_body

        for attempt in range(self.max_retries + 1):
            try:
                hop_url = current_url
                hop_method = current_method
                hop_json = current_json

                for hop in range(self.max_redirects + 1):
                    if self.dns_check:
                        validate_dns_resolution(hop_url, resolver=self._dns_resolver)

                    await self._throttle()

                    req_kwargs: Dict[str, Any] = {}
                    if headers is not None:
                        req_kwargs["headers"] = headers
                    if hop_json is not None and hop_method == "POST":
                        req_kwargs["json"] = hop_json

                    async with client.stream(hop_method, hop_url, **req_kwargs) as response:
                        if response.status_code in REDIRECT_STATUS_CODES:
                            location = response.headers.get("location")
                            if hop >= self.max_redirects:
                                raise SSRFError(
                                    f"Maksimum yönlendirme sınırı ({self.max_redirects}) aşıldı."
                                )
                            hop_url = validate_redirect_url(hop_url, location or "")
                            if response.status_code == 303 or (
                                response.status_code in (301, 302) and hop_method == "POST"
                            ):
                                hop_method = "GET"
                                hop_json = None
                            continue

                        if response.status_code in RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                            retry_after = _parse_retry_after(response.headers.get("retry-after"))
                            delay = retry_after if retry_after is not None else (
                                self.backoff_base * (2 ** attempt) + random.uniform(0.0, 0.25)
                            )
                            await asyncio.sleep(delay)
                            break

                        response.raise_for_status()
                        body = await safe_read_response(response, self.max_response_size)
                        return str(response.url), body, response.headers
                else:
                    raise SSRFError(f"Maksimum yönlendirme sınırı ({self.max_redirects}) aşıldı.")
            except (SSRFError, ResponseTooLargeError):
                raise
            except (httpx.TimeoutException, httpx.ConnectError):
                if attempt >= self.max_retries:
                    raise
                delay = self.backoff_base * (2 ** attempt) + random.uniform(0.0, 0.25)
                await asyncio.sleep(delay)

        raise httpx.RequestError("İstek maksimum yeniden deneme sayısına ulaştı.")

    async def _send_request(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, bytes, httpx.Headers]:
        """Paylaşımlı client varsa onu kullanır, yoksa tekil güvenli client açıp kapatır."""
        if self._client is not None and not self._client.is_closed:
            return await self._send_with_client(
                self._client, method, url, headers=headers, json_body=json_body
            )
        async with self._build_httpx_client() as temp_client:
            return await self._send_with_client(
                temp_client, method, url, headers=headers, json_body=json_body
            )

    async def _fetch_and_parse(self, url: str) -> DailyGazette:
        """Belirtilen URL'ye istek atarak HTML yanıtını ayrıştırır ve hataları yönetir."""
        try:
            _, body, resp_headers = await self._send_request("GET", url)
            encoding = detect_html_encoding(body, content_type_header=resp_headers.get("content-type"))
            html_text = body.decode(encoding, errors="replace")
            return parse_gazette_html(html_text, base_url=self.BASE_URL)

        except SSRFError as e:
            logger.warning(f"SSRF engellendi: {e}")
            return DailyGazette(
                status=FetchStatus.SECURITY_BLOCKED,
                error=f"Güvenlik hatası: İzin verilmeyen URL ({e})",
            )
        except ResponseTooLargeError as e:
            logger.warning(f"Aşırı büyük yanıt engellendi: {e}")
            return DailyGazette(
                status=FetchStatus.SECURITY_BLOCKED,
                error=f"Güvenlik hatası: Yanıt boyutu sınırı aşıldı ({e})",
            )
        except httpx.TimeoutException as e:
            logger.error(f"Zaman aşımı hatası: {e}")
            return DailyGazette(
                status=FetchStatus.SOURCE_UNAVAILABLE,
                error=f"İstek zaman aşımına uğradı ({self.timeout}s): {str(e)}",
            )
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP Durum Hatası ({e.response.status_code}): {e}")
            if e.response.status_code == 404:
                return DailyGazette(
                    status=FetchStatus.NOT_FOUND,
                    error="Resmi Gazete içeriği bulunamadı (404 Not Found).",
                )
            return DailyGazette(
                status=FetchStatus.SOURCE_UNAVAILABLE,
                error=f"Sunucu hatası ({e.response.status_code}): {str(e)}",
            )
        except httpx.RequestError as e:
            logger.error(f"Bağlantı hatası: {e}")
            return DailyGazette(
                status=FetchStatus.SOURCE_UNAVAILABLE,
                error=f"Bağlantı hatası oluştu: {str(e)}",
            )
        except Exception as e:
            logger.error(f"Beklenmeyen hata: {e}")
            return DailyGazette(
                status=FetchStatus.ERROR,
                error=f"Beklenmeyen bir hata oluştu: {str(e)}",
            )

    async def get_todays_gazette(self) -> DailyGazette:
        """Günün yayımlanan Resmi Gazete içeriğini çeker ve modeller."""
        return await self._fetch_and_parse(self.BASE_URL)

    async def get_gazette_by_date(
        self,
        tarih: Union[str, datetime.date],
        mukerrer: Optional[int] = None,
    ) -> DailyGazette:
        """Belirtilen tarih ve mükerrer numarasına göre Resmi Gazete içeriğini çeker."""
        try:
            iso_date = normalize_iso_date(tarih)
        except Exception as e:
            return DailyGazette(
                status=FetchStatus.INVALID_INPUT,
                error=f"Geçersiz tarih formatı: {e}. 'GG.AA.YYYY' veya 'YYYY-MM-DD' kullanın.",
            )

        url = f"{self.BASE_URL}/fihrist?tarih={iso_date}"
        if mukerrer is not None:
            try:
                mukerrer_int = validate_mukerrer(mukerrer)
                url += f"&mukerrer={mukerrer_int}"
            except ValueError as e:
                return DailyGazette(status=FetchStatus.INVALID_INPUT, error=str(e))

        gazette = await self._fetch_and_parse(url)

        # Kaynak, yayımlanmamış bir tarih için en son sayıyı döndürebilir.
        published = parse_tr_long_date(gazette.tarih)
        wrong_date = published is not None and published.isoformat() != iso_date
        is_empty = not gazette.items and not gazette.tarih

        if not gazette.error and (is_empty or wrong_date):
            return DailyGazette(
                status=FetchStatus.NOT_PUBLISHED,
                error=f"Belirtilen tarihte ({iso_date}) yayımlanmış Resmi Gazete sayısı bulunamadı.",
            )

        return gazette

    async def search(self, criteria: SearchCriteria) -> SearchResponse:
        """Resmi Gazete arama sisteminde (/Home/Filter) filtreleme sorgusu yürütür."""
        try:
            payload = build_filter_payload(criteria)
        except Exception as e:
            return SearchResponse(
                status=FetchStatus.INVALID_INPUT,
                error=f"Arama parametresi hatası: {e}",
            )

        search_headers = _build_search_headers(self.headers, self.BASE_URL)

        try:
            _, body, _ = await self._send_request(
                "POST", self.FILTER_ENDPOINT, headers=search_headers, json_body=payload
            )
            try:
                data = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                return SearchResponse(
                    status=FetchStatus.SCHEMA_CHANGED,
                    error=f"Arama yanıtı geçerli JSON değil: {e}",
                )

            if not isinstance(data, dict) or "data" not in data or not isinstance(data["data"], list):
                return SearchResponse(
                    status=FetchStatus.SCHEMA_CHANGED,
                    error="Arama yanıtı beklenen şemayla uyuşmuyor ('data' listesi eksik).",
                )

            total_count = data.get("recordsFiltered", data.get("recordsTotal", 0))
            results = parse_search_items(data["data"], base_url=self.BASE_URL)

            return SearchResponse(
                total_count=total_count,
                page=criteria.page,
                page_size=criteria.page_size,
                results=results,
                status=FetchStatus.SUCCESS,
            )
        except Exception as e:
            return _handle_search_error(e, self.timeout)

    async def discover_issues(
        self,
        tarih: Union[str, datetime.date],
        *,
        max_mukerrer: int = 5,
    ) -> List[DailyGazette]:
        """
        Belirtilen tarihe ait normal ve tüm mükerrer Resmi Gazete sayılarını keşfeder.

        Yayımlanmamış gün için boş liste döner. Kaynağa ulaşılamaması gibi hatalar,
        `error` alanı dolu bir kayıt olarak listenin sonunda yer alır.
        """
        issues: List[DailyGazette] = []
        primary = await self.get_gazette_by_date(tarih)
        if primary.error and primary.status != FetchStatus.NOT_PUBLISHED:
            return [primary]
        if not primary.error:
            issues.append(primary)

        for muk_no in range(1, max(0, max_mukerrer) + 1):
            supp = await self.get_gazette_by_date(tarih, mukerrer=muk_no)
            if supp.error:
                if supp.status not in (FetchStatus.NOT_PUBLISHED, FetchStatus.NOT_FOUND):
                    issues.append(supp)
                break
            # Kaynak, bulunmayan mükerrer numarası için normal bir sayıyı döndürür.
            if not supp.mukerrer or supp in issues:
                break
            issues.append(supp)

        return issues

    async def get_document_content(
        self,
        url: str,
        *,
        extract_pdf: bool = True,
        max_pdf_pages: int = DEFAULT_MAX_PDF_PAGES,
    ) -> GazetteDocument:
        """Verilen Resmi Gazete doküman URL'sinden (HTM/HTML veya PDF) metin içeriğini ve provenance bilgisini çeker."""
        raw_target = url if url.startswith("http") else urljoin(self.BASE_URL, url)
        try:
            target_url = validate_target_url(raw_target)
        except SSRFError as e:
            logger.warning(f"Doküman SSRF engellendi: {e}")
            return GazetteDocument(
                url=url,
                status=FetchStatus.SECURITY_BLOCKED,
                error=f"Güvenlik hatası: İzin verilmeyen veya güvensiz URL ({e})",
            )

        is_pdf_url = target_url.lower().endswith(".pdf")
        if is_pdf_url and not extract_pdf:
            return GazetteDocument(
                url=target_url,
                content_type="application/pdf",
                status=FetchStatus.SUCCESS,
                icerik=(
                    f"Bu doküman doğrudan bir PDF dosyasıdır: {target_url}\n"
                    "PDF içeriğini incelemek için PDF okuyucu veya markitdown aracını kullanabilirsiniz."
                ),
            )

        if is_pdf_url:
            # pypdf kurulu değilse ağa çıkmadan geriye dönük uyumlu bilgi mesajı dön
            try:
                import pypdf  # noqa: F401
            except ImportError:
                return GazetteDocument(
                    url=target_url,
                    content_type="application/pdf",
                    status=FetchStatus.SUCCESS,
                    icerik=(
                        f"Bu doküman doğrudan bir PDF dosyasıdır: {target_url}\n"
                        "PDF içeriğini incelemek için PDF okuyucu, markitdown veya "
                        "`pip install 'resmi-gazete-cli[pdf]'` kullanabilirsiniz."
                    ),
                )

        try:
            final_url, body, resp_headers = await self._send_request("GET", target_url)
            content_type_header = resp_headers.get("content-type", "")
            is_pdf_response = is_pdf_url or "application/pdf" in content_type_header.lower() or body.startswith(b"%PDF")

            if is_pdf_response:
                provenance = DocumentProvenance(
                    source_url=final_url,
                    fetched_at=utc_now_iso(),
                    sha256=compute_sha256(body),
                    content_length=len(body),
                    encoding=None,
                    content_type="application/pdf",
                )
                pages, pdf_err = extract_pdf_pages(body, max_pages=max_pdf_pages)
                if pdf_err == "pypdf_missing":
                    return GazetteDocument(
                        url=final_url,
                        content_type="application/pdf",
                        provenance=provenance,
                        status=FetchStatus.SUCCESS,
                        icerik=(
                            f"Bu doküman doğrudan bir PDF dosyasıdır: {final_url}\n"
                            "PDF metni çıkarmak için `pip install 'resmi-gazete-cli[pdf]'` kurun."
                        ),
                    )
                if pdf_err:
                    return GazetteDocument(
                        url=final_url,
                        content_type="application/pdf",
                        provenance=provenance,
                        status=FetchStatus.ERROR,
                        error=pdf_err,
                    )
                combined = "\n\n".join(p.text for p in pages if p.text)
                return GazetteDocument(
                    url=final_url,
                    content_type="application/pdf",
                    icerik=combined,
                    pages=pages,
                    provenance=provenance,
                    status=FetchStatus.SUCCESS,
                )

            text, encoding = _clean_document_html(body, content_type_header=content_type_header)
            provenance = DocumentProvenance(
                source_url=final_url,
                fetched_at=utc_now_iso(),
                sha256=compute_sha256(body),
                content_length=len(body),
                encoding=encoding,
                content_type="text/html",
            )
            return GazetteDocument(
                url=final_url,
                content_type="text/html",
                icerik=text,
                provenance=provenance,
                status=FetchStatus.SUCCESS,
            )
        except Exception as e:
            return _handle_document_error(e, target_url, self.timeout)

    async def download_document(
        self,
        url: str,
        dest_dir: Union[str, os.PathLike],
        *,
        filename: Optional[str] = None,
    ) -> DocumentDownloadResult:
        """Orijinal Resmi Gazete belgesini (HTML/PDF) SSRF ve path traversal korumasıyla yerel diske indirir."""
        raw_target = url if url.startswith("http") else urljoin(self.BASE_URL, url)
        try:
            target_url = validate_target_url(raw_target)
        except SSRFError as e:
            return DocumentDownloadResult(
                url=url,
                status=FetchStatus.SECURITY_BLOCKED,
                error=f"Güvenlik hatası: İzin verilmeyen veya güvensiz URL ({e})",
            )

        try:
            final_url, body, resp_headers = await self._send_request("GET", target_url)
            ct = resp_headers.get("content-type", "")
            is_pdf = final_url.lower().endswith(".pdf") or "application/pdf" in ct.lower() or body.startswith(b"%PDF")
            fallback_ext = ".pdf" if is_pdf else ".htm"
            safe_name = sanitize_filename(filename or final_url, fallback_ext=fallback_ext)

            dest_path = pathlib.Path(dest_dir).resolve()
            dest_path.mkdir(parents=True, exist_ok=True)
            target_file = (dest_path / safe_name).resolve()
            if dest_path not in target_file.parents:
                return DocumentDownloadResult(
                    url=final_url,
                    status=FetchStatus.SECURITY_BLOCKED,
                    error="Güvenlik hatası: Geçersiz hedef dosya yolu engellendi.",
                )

            fd, tmp_name = tempfile.mkstemp(dir=str(dest_path), prefix=".rg_tmp_")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(body)
                os.replace(tmp_name, target_file)
            except Exception:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise

            provenance = DocumentProvenance(
                source_url=final_url,
                fetched_at=utc_now_iso(),
                sha256=compute_sha256(body),
                content_length=len(body),
                encoding=None if is_pdf else detect_html_encoding(body, content_type_header=ct),
                content_type="application/pdf" if is_pdf else "text/html",
            )
            return DocumentDownloadResult(
                url=final_url,
                saved_path=str(target_file),
                provenance=provenance,
                status=FetchStatus.SUCCESS,
            )
        except SSRFError as e:
            return DocumentDownloadResult(
                url=target_url,
                status=FetchStatus.SECURITY_BLOCKED,
                error=f"Güvenlik hatası: {e}",
            )
        except ResponseTooLargeError as e:
            return DocumentDownloadResult(
                url=target_url,
                status=FetchStatus.SECURITY_BLOCKED,
                error=f"Güvenlik hatası: {e}",
            )
        except Exception as e:
            return DocumentDownloadResult(
                url=target_url,
                status=FetchStatus.ERROR,
                error=f"Belge indirilirken hata oluştu: {e}",
            )


__all__ = [
    "ResmiGazeteClient",
    "check_response_size",
    "normalize_iso_date",
    "safe_iso_date",
    "to_tr_date_format",
    "build_filter_payload",
    "parse_search_items",
]
