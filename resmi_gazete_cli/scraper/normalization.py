import datetime
import re
import unicodedata
from typing import Optional, Union

MEVZUAT_ALIASES = {
    "anayasa": "0010.02",
    "kanun": "0010",
    "kanunlar": "0010",
    "kararname": "0010.03",
    "cb-kararname": "0010.03",
    "cb-karar": "0010.04",
    "cumhurbaskani-karari": "0010.04",
    "yonetmelik": "0450.01",
    "yonetmelikler": "0450.01",
    "teblig": "0500",
    "tebligler": "0500",
    "genelge": "0490",
    "genelgeler": "0490",
    "aym": "0540",
    "anayasa-mahkemesi": "0540",
    "yargitay": "0550",
    "danistay": "0560",
    "sayistay": "0610",
    "atama": "0280",
}

# Resmi koda karşılık gelen kategori adlarının tekil/çoğul ortak kökü (normalize edilmiş).
MEVZUAT_CATEGORY_STEMS = {
    "0010": "kanun",
    "0010.02": "anayasa",
    "0010.03": "cumhurbaskanligi kararname",
    "0010.04": "cumhurbaskani karar",
    "0280": "atama karar",
    "0450.01": "yonetmelik",
    "0490": "genelge",
    "0500": "teblig",
    "0540": "anayasa mahkemesi karar",
    "0550": "yargitay",
    "0560": "danistay",
    "0610": "sayistay",
}

_TR_MONTHS = (
    "ocak", "subat", "mart", "nisan", "mayis", "haziran",
    "temmuz", "agustos", "eylul", "ekim", "kasim", "aralik",
)

MUKERRER_ALIASES = {
    "hayir": "HAYIR",
    "false": "HAYIR",
    "0": "HAYIR",
    "evet": "EVET",
    "true": "EVET",
    "1": "EVET",
    "2": "EVET2",
    "3": "EVET3",
    "4": "EVET4",
    "5": "EVET5",
}


def tr_lower(text: str) -> str:
    """Türkçe İ/i ve I/ı karakterlerini koruyarak küçük harfe çevirir."""
    if not text:
        return ""
    tr_map = str.maketrans({"İ": "i", "I": "ı"})
    return unicodedata.normalize("NFC", text.translate(tr_map).lower())


def _tr_ascii_key(text: str) -> str:
    """Takma ad eşleştirmesi için Türkçe karakterleri ASCII karşılıklarına indirger."""
    lowered = tr_lower(text.strip())
    ascii_map = str.maketrans({"ğ": "g", "ü": "u", "ş": "s", "ı": "i", "ö": "o", "ç": "c"})
    return lowered.translate(ascii_map)


def resolve_mevzuat_turu(value: str) -> str:
    """Mevzuat türü takma adını (örn. 'teblig', 'TEBLİĞ', 'kanun') resmi koda çevirir."""
    cleaned = value.strip()
    if not cleaned:
        return ""
    key = _tr_ascii_key(cleaned)
    return MEVZUAT_ALIASES.get(key, cleaned)


def resolve_mukerrer(value: str) -> str:
    """Mükerrer takma adını ('hayir', 'evet', '1', '2' vb.) resmi koda çevirir."""
    cleaned = value.strip()
    if not cleaned:
        return ""
    key = _tr_ascii_key(cleaned)
    return MUKERRER_ALIASES.get(key, cleaned)


def normalize_iso_date(target_date: Union[str, datetime.date, datetime.datetime]) -> str:
    """Tarih girdisini sıkı doğrulama ile 'YYYY-MM-DD' formatına dönüştürür."""
    if isinstance(target_date, datetime.datetime):
        return target_date.date().isoformat()
    if isinstance(target_date, datetime.date):
        return target_date.isoformat()

    if not isinstance(target_date, str):
        raise ValueError("Tarih değeri metin veya datetime.date olmalıdır.")

    date_str = target_date.strip()
    if not date_str:
        raise ValueError("Tarih boş olamaz.")

    if "." in date_str:
        return datetime.datetime.strptime(date_str, "%d.%m.%Y").date().isoformat()
    if "/" in date_str:
        return datetime.datetime.strptime(date_str, "%d/%m/%Y").date().isoformat()

    # Sıkı ISO-8601 (YYYY-MM-DD) doğrulaması
    if len(date_str) != 10 or date_str[4] != "-" or date_str[7] != "-":
        raise ValueError(f"Geçersiz tarih formatı: '{date_str}'. 'GG.AA.YYYY' veya 'YYYY-MM-DD' kullanın.")
    return datetime.date.fromisoformat(date_str).isoformat()


def safe_iso_date(target_date: Optional[Union[str, datetime.date, datetime.datetime]]) -> str:
    """Tarih girdisini doğrular ve boş değilse 'YYYY-MM-DD' formatına çevirir."""
    if target_date is None or (isinstance(target_date, str) and not target_date.strip()):
        return ""
    return normalize_iso_date(target_date)


def to_tr_date_format(target_date: Optional[Union[str, datetime.date, datetime.datetime]]) -> str:
    """Tarih girdisini doğrular ve 'GG.AA.YYYY' formatına dönüştürür."""
    iso = safe_iso_date(target_date)
    if not iso:
        return ""
    return datetime.date.fromisoformat(iso).strftime("%d.%m.%Y")


def parse_tr_long_date(text: Optional[str]) -> Optional[datetime.date]:
    """'18 Kasım 2026' biçimindeki tarihi çözer; tanınmayan biçimde None döner."""
    match = re.fullmatch(r"(\d{1,2})\s+(\w+)\s+(\d{4})", (text or "").strip())
    if not match:
        return None
    day, month, year = match.groups()
    try:
        return datetime.date(int(year), _TR_MONTHS.index(_tr_ascii_key(month)) + 1, int(day))
    except ValueError:
        return None


def validate_date_range(start_iso: str, end_iso: str) -> None:
    """Başlangıç tarihinin bitiş tarihinden büyük olmadığını doğrular."""
    if start_iso and end_iso:
        start_d = datetime.date.fromisoformat(start_iso)
        end_d = datetime.date.fromisoformat(end_iso)
        if start_d > end_d:
            raise ValueError(
                f"Başlangıç tarihi ({start_iso}) bitiş tarihinden ({end_iso}) büyük olamaz."
            )


def validate_mukerrer(mukerrer: Optional[int]) -> Optional[int]:
    """Mükerrer numarasının pozitif tamsayı olduğunu doğrular."""
    if mukerrer is None:
        return None
    if isinstance(mukerrer, bool):
        raise ValueError("Geçersiz mükerrer parametresi. Pozitif tamsayı olmalıdır.")
    try:
        val = int(mukerrer)
    except (ValueError, TypeError) as exc:
        raise ValueError("Geçersiz mükerrer parametresi. Pozitif tamsayı olmalıdır.") from exc
    if val < 1:
        raise ValueError("Mükerrer numarası 1 veya daha büyük olmalıdır.")
    return val
