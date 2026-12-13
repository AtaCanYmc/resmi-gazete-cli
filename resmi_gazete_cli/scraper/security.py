import ipaddress
import socket
from typing import Callable, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse
import httpx

# Güvenli varsayılan: Yalnızca T.C. Resmi Gazete ve ilişkili kamu mevzuat alan adları
DEFAULT_ALLOWED_DOMAINS: Set[str] = {
    "resmigazete.gov.tr",
    "www.resmigazete.gov.tr",
    "mevzuat.gov.tr",
    "www.mevzuat.gov.tr",
}

# Bellek ve DoS koruması: Maksimum yanıt boyutu (10 MB)
MAX_RESPONSE_SIZE: int = 10 * 1024 * 1024

# Yönlendirme döngüsü koruması
MAX_REDIRECTS: int = 5


class SecurityError(Exception):
    """Güvenlik denetimi ihlali genel istisnası."""
    pass


class SSRFError(SecurityError):
    """İzin verilmeyen ana makine veya SSRF girişimlerinde fırlatılır."""
    pass


class ResponseTooLargeError(SecurityError):
    """Sunucu yanıtı izin verilen maksimum boyutu aştığında fırlatılır."""
    pass


def _is_public_ip(ip_str: str) -> bool:
    """IP adresinin genel (public/global) yönlendirilebilir bir adres olup olmadığını kontrol eder."""
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _is_safe_ip(hostname: str) -> bool:
    """Hostname ham bir IP adresi ise reddeder (yalnızca alan adı izin verilir)."""
    try:
        ipaddress.ip_address(hostname)
        return False
    except ValueError:
        return True


def _is_allowed_domain(hostname: str, allowed: Set[str]) -> bool:
    """Hostname'in izin verilen alan adı veya alt alan adı olup olmadığını doğrular."""
    for allowed_domain in allowed:
        allowed_domain = allowed_domain.lower()
        if hostname == allowed_domain or hostname.endswith("." + allowed_domain):
            return True
    return False


def is_safe_url(url: str, allowed_domains: Optional[Set[str]] = None) -> bool:
    """
    Verilen URL'nin şema, alan adı, kimlik bilgisi, port ve IP kısıtlamalarına uygunluğunu denetler.

    Kurallar:
    1. Yalnızca 'http' ve 'https' şemalarına izin verilir.
    2. URL içinde kullanıcı adı veya parola bulunamaz.
    3. Ana makine (hostname) boş olamaz ve ham IP adresi olamaz.
    4. Yalnızca izin verilen alan adlarına (veya alt alan adlarına) erişilebilir.
    5. Özel portlara (80 ve 443 dışı) veya hatalı portlara izin verilmez.
    """
    if not url or not isinstance(url, str):
        return False

    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False

    if parsed.scheme.lower() not in ("http", "https"):
        return False

    if parsed.username is not None or parsed.password is not None:
        return False

    hostname = parsed.hostname
    if not hostname:
        return False
    hostname = hostname.lower()

    if not _is_safe_ip(hostname):
        return False

    try:
        port = parsed.port
    except ValueError:
        return False

    if port is not None and port not in (80, 443):
        return False

    allowed = allowed_domains if allowed_domains is not None else DEFAULT_ALLOWED_DOMAINS
    return _is_allowed_domain(hostname, allowed)


def validate_target_url(url: str, allowed_domains: Optional[Set[str]] = None) -> str:
    """
    URL'yi doğrular; güvenli değilse SSRFError fırlatır, güvenliyse temizlenmiş URL döner.
    """
    clean_url = url.strip() if isinstance(url, str) else ""
    if not is_safe_url(clean_url, allowed_domains=allowed_domains):
        raise SSRFError(
            f"Güvenlik Uyarısı: İzin verilmeyen veya güvensiz hedef URL engellendi: '{clean_url}'"
        )
    return clean_url


def validate_redirect_url(
    current_url: str,
    location: str,
    allowed_domains: Optional[Set[str]] = None,
) -> str:
    """
    Yönlendirme hedefini istek atılmadan önce doğrular.
    HTTPS -> HTTP protokol düşürmesini (downgrade) ve izin verilmeyen hedefleri engeller.
    """
    if not location or not isinstance(location, str):
        raise SSRFError("Güvenlik Uyarısı: Boş yönlendirme hedefi engellendi.")

    resolved_url = urljoin(current_url, location.strip())
    validated = validate_target_url(resolved_url, allowed_domains=allowed_domains)

    current_scheme = urlparse(current_url).scheme.lower()
    next_scheme = urlparse(validated).scheme.lower()
    if current_scheme == "https" and next_scheme == "http":
        raise SSRFError(
            f"Güvenlik Uyarısı: HTTPS'ten HTTP'ye güvensiz yönlendirme (downgrade) engellendi: '{validated}'"
        )
    return validated


def validate_dns_resolution(
    url: str,
    resolver: Optional[Callable[[str, int], List[Tuple]]] = None,
) -> None:
    """
    URL'deki alan adının DNS çözümlemesini yapar ve özel/yerel IP adreslerine
    çözümlenmesini (DNS rebinding / dahili ağ erişimi) engeller.
    """
    parsed = urlparse(url)
    hostname = parsed.hostname
    if not hostname:
        raise SSRFError(f"Güvenlik Uyarısı: Geçersiz alan adı: '{url}'")

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    resolve_fn = resolver or (lambda h, p: socket.getaddrinfo(h, p, type=socket.SOCK_STREAM))

    try:
        infos = resolve_fn(hostname, port)
    except socket.gaierror as exc:
        raise SSRFError(f"Güvenlik Uyarısı: Alan adı çözümlenemedi '{hostname}': {exc}") from exc

    if not infos:
        raise SSRFError(f"Güvenlik Uyarısı: Alan adı için IP adresi bulunamadı: '{hostname}'")

    for info in infos:
        sockaddr = info[4]
        ip_str = sockaddr[0]
        if not _is_public_ip(ip_str):
            raise SSRFError(
                f"Güvenlik Uyarısı: '{hostname}' özel/yerel IP adresine ({ip_str}) çözümlendi."
            )


async def safe_read_response(response: httpx.Response, max_size: int = MAX_RESPONSE_SIZE) -> bytes:
    """
    HTTP yanıtını bellek taşmasına (DoS) karşı korumalı şekilde akış halinde okur.
    Hem Content-Length hem de açılmış (decompressed) akış boyutunu sınırlar.
    Maksimum boyutu aşan yanıtlar ResponseTooLargeError fırlatır.
    """
    content_length = response.headers.get("content-length")
    if content_length and content_length.isdigit():
        if int(content_length) > max_size:
            raise ResponseTooLargeError(
                f"Sunucu yanıt boyutu ({int(content_length)} bayt) izin verilen sınırı ({max_size} bayt) aşıyor."
            )

    chunks = []
    total_bytes = 0
    async for chunk in response.aiter_bytes():
        total_bytes += len(chunk)
        if total_bytes > max_size:
            raise ResponseTooLargeError(
                f"İndirilen veri boyutu izin verilen sınırı ({max_size} bayt) aştı."
            )
        chunks.append(chunk)

    return b"".join(chunks)
