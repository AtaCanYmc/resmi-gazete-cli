import asyncio
import smtplib
from email.message import EmailMessage
from typing import List, Optional, Tuple
import httpx

from .engine import WatchMatch


def format_match_message(match: WatchMatch) -> str:
    """Eşleşen belgeyi insan-okunur kısa bildirim metnine dönüştürür."""
    doc = match.document
    kws = ", ".join(match.matched_keywords)
    lines = [
        f"[Resmî Gazete Takip: {match.rule_name}]",
        f"Başlık: {doc.baslik}",
    ]
    if doc.tarih or doc.sayi:
        lines.append(f"Tarih/Sayı: {doc.tarih or '-'} / {doc.sayi or '-'}")
    if doc.kategori:
        lines.append(f"Kategori: {doc.kategori}")
    lines.append(f"Eşleşen: {kws}")
    if doc.url:
        lines.append(f"Bağlantı: {doc.url}")
    return "\n".join(lines)


class TelegramNotifier:
    """Telegram Bot API üzerinden bildirim göndericisi."""

    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        *,
        timeout: int = 15,
        max_retries: int = 2,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self._transport = transport

    async def send(self, match: WatchMatch) -> Tuple[bool, Optional[str]]:
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload = {"chat_id": self.chat_id, "text": format_match_message(match)}
        kwargs = {"timeout": self.timeout}
        if self._transport is not None:
            kwargs["transport"] = self._transport

        last_err: Optional[str] = None
        async with httpx.AsyncClient(**kwargs) as client:
            for attempt in range(self.max_retries + 1):
                try:
                    resp = await client.post(url, json=payload)
                    if resp.status_code < 300:
                        return True, None
                    last_err = f"HTTP {resp.status_code}"
                except Exception as exc:
                    last_err = str(exc)
                if attempt < self.max_retries:
                    await asyncio.sleep(0.1 * (attempt + 1))
        return False, last_err


class WebhookNotifier:
    """Generic JSON webhook, Slack, Discord, Teams ve ntfy uyumlu HTTP POST bildirim göndericisi."""

    def __init__(
        self,
        webhook_url: str,
        *,
        timeout: int = 15,
        max_retries: int = 2,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.webhook_url = webhook_url
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self._transport = transport

    async def send(self, match: WatchMatch) -> Tuple[bool, Optional[str]]:
        payload = {
            "rule": match.rule_name,
            "matched_keywords": match.matched_keywords,
            "text": format_match_message(match),
            "document": match.document.model_dump(),
        }
        kwargs = {"timeout": self.timeout}
        if self._transport is not None:
            kwargs["transport"] = self._transport

        last_err: Optional[str] = None
        async with httpx.AsyncClient(**kwargs) as client:
            for attempt in range(self.max_retries + 1):
                try:
                    resp = await client.post(self.webhook_url, json=payload)
                    if resp.status_code < 300:
                        return True, None
                    last_err = f"HTTP {resp.status_code}"
                except Exception as exc:
                    last_err = str(exc)
                if attempt < self.max_retries:
                    await asyncio.sleep(0.1 * (attempt + 1))
        return False, last_err


class EmailNotifier:
    """SMTP (STARTTLS) üzerinden e-posta bildirim göndericisi."""

    def __init__(
        self,
        smtp_host: str,
        smtp_port: int,
        sender: str,
        recipients: List[str],
        *,
        username: Optional[str] = None,
        password: Optional[str] = None,
        use_tls: bool = True,
    ):
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.sender = sender
        self.recipients = recipients
        self.username = username
        self.password = password
        self.use_tls = use_tls

    def _send_sync(self, match: WatchMatch) -> None:
        msg = EmailMessage()
        msg["Subject"] = f"Resmî Gazete Takip [{match.rule_name}]: {match.document.baslik[:80]}"
        msg["From"] = self.sender
        msg["To"] = ", ".join(self.recipients)
        msg.set_content(format_match_message(match))

        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=15) as server:
            if self.use_tls:
                server.starttls()
            if self.username and self.password:
                server.login(self.username, self.password)
            server.send_message(msg)

    async def send(self, match: WatchMatch) -> Tuple[bool, Optional[str]]:
        try:
            await asyncio.to_thread(self._send_sync, match)
            return True, None
        except Exception as exc:
            return False, str(exc)
