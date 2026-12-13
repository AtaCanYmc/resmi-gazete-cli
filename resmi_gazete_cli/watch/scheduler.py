import asyncio
import datetime
import re
from typing import Awaitable, Callable, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Europe/Istanbul"
_ISTANBUL_FALLBACK = datetime.timezone(datetime.timedelta(hours=3), name="Europe/Istanbul")


def _resolve_timezone(tz_name: str) -> datetime.tzinfo:
    """Saat dilimini çözümler; Windows ortamında tzdata yoksa Europe/Istanbul için UTC+3 fallback kullanır."""
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        if tz_name == DEFAULT_TIMEZONE:
            return _ISTANBUL_FALLBACK
        raise


def parse_interval_seconds(spec: str) -> int:
    """'30m', '1h', '45s' gibi aralık ifadelerini saniyeye çevirir."""
    cleaned = spec.strip().lower()
    match = re.fullmatch(r"(\d+)\s*([smhd])", cleaned)
    if not match:
        raise ValueError(f"Geçersiz zaman aralığı: '{spec}'. Örn: '30m', '1h', '60s'.")
    amount = int(match.group(1))
    unit = match.group(2)
    if amount <= 0:
        raise ValueError("Zaman aralığı pozitif olmalıdır.")
    multipliers = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return amount * multipliers[unit]


class WatchScheduler:
    """Europe/Istanbul saat dilimine duyarlı periyodik takip zamanlayıcısı."""

    def __init__(self, interval: str = "30m", timezone: str = DEFAULT_TIMEZONE):
        self.interval_seconds = parse_interval_seconds(interval)
        self.timezone = _resolve_timezone(timezone)

    def now(self) -> datetime.datetime:
        """Yapılandırılmış saat dilimindeki güncel zamanı döner."""
        return datetime.datetime.now(self.timezone)

    def next_run_at(self, from_dt: Optional[datetime.datetime] = None) -> datetime.datetime:
        """Bir sonraki çalışma zamanını hesaplar."""
        base = from_dt or self.now()
        return base + datetime.timedelta(seconds=self.interval_seconds)

    async def run_loop(
        self,
        callback: Callable[[], Awaitable[None]],
        *,
        max_iterations: Optional[int] = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> int:
        """Periyodik döngüyü çalıştırır (test için max_iterations ve sleep_fn enjekte edilebilir)."""
        runs = 0
        while max_iterations is None or runs < max_iterations:
            await callback()
            runs += 1
            if max_iterations is not None and runs >= max_iterations:
                break
            await sleep_fn(self.interval_seconds)
        return runs
