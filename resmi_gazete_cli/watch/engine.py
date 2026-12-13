import json
import os
import pathlib
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Union
from pydantic import BaseModel, Field

from resmi_gazete_cli.scraper.documents import utc_now_iso
from resmi_gazete_cli.scraper.models import CanonicalDocument
from resmi_gazete_cli.storage.store import DEFAULT_ARCHIVE_PATH, normalize_fts_text

DEFAULT_WATCH_DB_PATH = DEFAULT_ARCHIVE_PATH


class WatchRule(BaseModel):
    """Mevzuat takip kuralı modeli."""

    name: str = Field(..., min_length=1, max_length=100, description="Benzersiz takip kuralı adı")
    keywords: List[str] = Field(default_factory=list, description="Aranacak anahtar kelimeler")
    match: str = Field("any", description="Eşleştirme modu: 'any' (herhangi biri) veya 'all' (tümü)")
    mevzuat_turu: Optional[str] = Field(None, description="Opsiyonel mevzuat türü filtresi (örn. teblig, yonetmelik)")
    categories: List[str] = Field(default_factory=list, description="Opsiyonel kategori/bölüm filtreleri")
    notifications: List[str] = Field(default_factory=list, description="Bildirim kanalları (telegram, webhook, email)")
    enabled: bool = Field(True, description="Kuralın aktif olup olmadığı")


class WatchMatch(BaseModel):
    """Bir kural ile eşleşen tekil belge kaydı."""

    rule_name: str
    document: CanonicalDocument
    matched_keywords: List[str] = Field(default_factory=list)


class WatchRunReport(BaseModel):
    """Tek bir watch çalıştırmasının özet raporu."""

    checked_documents: int = 0
    matched_count: int = 0
    delivered_count: int = 0
    deduplicated_count: int = 0
    failed_deliveries: int = 0
    matches: List[WatchMatch] = Field(default_factory=list)


SECTOR_PRESETS: Dict[str, WatchRule] = {
    "banking": WatchRule(
        name="banking",
        keywords=["BDDK", "TCMB", "MASAK", "bankacılık", "ödeme hizmetleri", "elektronik para"],
        match="any",
    ),
    "tax": WatchRule(
        name="tax",
        keywords=["vergi", "KDV", "ÖTV", "gelir vergisi", "kurumlar vergisi", "mali"],
        match="any",
    ),
    "kvkk": WatchRule(
        name="kvkk",
        keywords=["KVKK", "kişisel verilerin korunması", "kişisel veri", "siber güvenlik"],
        match="any",
    ),
    "legal": WatchRule(
        name="legal",
        keywords=["Anayasa Mahkemesi", "Yargıtay", "Danıştay", "kanun", "yönetmelik"],
        match="any",
    ),
    "procurement": WatchRule(
        name="procurement",
        keywords=["kamu ihale", "ihale", "artırma", "eksiltme"],
        match="any",
    ),
    "energy": WatchRule(
        name="energy",
        keywords=["EPDK", "enerji", "elektrik piyasası", "doğal gaz", "lisans"],
        match="any",
    ),
    "hr": WatchRule(
        name="hr",
        keywords=["iş kanunu", "SGK", "sosyal güvenlik", "asgari ücret", "çalışma hayatı"],
        match="any",
    ),
    "tech": WatchRule(
        name="tech",
        keywords=["yapay zeka", "dijital hizmet", "elektronik haberleşme", "BTK", "teknoloji"],
        match="any",
    ),
}


def match_rule(rule: WatchRule, doc: CanonicalDocument, *, body_text: str = "") -> List[str]:
    """Bir belgenin kural ile eşleşip eşleşmediğini kontrol eder; eşleşen anahtar kelimeleri döner."""
    if not rule.enabled:
        return []

    haystack_parts = [
        doc.baslik or "",
        doc.kategori or "",
        doc.bolum or "",
        doc.alt_kategori or "",
        doc.mevzuat_adi or "",
        body_text or "",
    ]
    haystack = normalize_fts_text(" ".join(haystack_parts))

    if rule.mevzuat_turu:
        tur_norm = normalize_fts_text(rule.mevzuat_turu)
        cat_haystack = normalize_fts_text(" ".join(filter(None, [doc.mevzuat_adi, doc.kategori, doc.alt_kategori])))
        if tur_norm not in cat_haystack:
            return []

    if rule.categories:
        cat_haystack = normalize_fts_text(" ".join(filter(None, [doc.kategori, doc.bolum, doc.alt_kategori])))
        if not any(normalize_fts_text(c) in cat_haystack for c in rule.categories):
            return []

    if not rule.keywords:
        return ["*"]

    matched = [kw for kw in rule.keywords if normalize_fts_text(kw) in haystack]
    if rule.match.lower() == "all":
        return matched if len(matched) == len(rule.keywords) else []
    return matched


class WatchStore:
    """SQLite tabanlı watchlist kuralları ve mükerrer bildirim engelleme (deduplication) deposu."""

    def __init__(self, db_path: Union[str, os.PathLike] = DEFAULT_WATCH_DB_PATH):
        self.db_path = pathlib.Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._init_schema()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "WatchStore":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS watch_rules (
                    name TEXT PRIMARY KEY,
                    keywords_json TEXT NOT NULL,
                    match_mode TEXT NOT NULL DEFAULT 'any',
                    mevzuat_turu TEXT,
                    categories_json TEXT NOT NULL DEFAULT '[]',
                    notifications_json TEXT NOT NULL DEFAULT '[]',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watch_deliveries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rule_name TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 1,
                    error TEXT,
                    delivered_at TEXT NOT NULL,
                    UNIQUE(rule_name, document_id, channel)
                );
                """
            )

    def add_rule(self, rule: WatchRule) -> WatchRule:
        """Yeni bir takip kuralı ekler veya aynı isimli kuralı günceller."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO watch_rules(
                    name, keywords_json, match_mode, mevzuat_turu,
                    categories_json, notifications_json, enabled, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    keywords_json = excluded.keywords_json,
                    match_mode = excluded.match_mode,
                    mevzuat_turu = excluded.mevzuat_turu,
                    categories_json = excluded.categories_json,
                    notifications_json = excluded.notifications_json,
                    enabled = excluded.enabled,
                    updated_at = excluded.updated_at
                """,
                (
                    rule.name,
                    json.dumps(rule.keywords, ensure_ascii=False),
                    rule.match,
                    rule.mevzuat_turu,
                    json.dumps(rule.categories, ensure_ascii=False),
                    json.dumps(rule.notifications, ensure_ascii=False),
                    1 if rule.enabled else 0,
                    utc_now_iso(),
                ),
            )
        return rule

    def list_rules(self) -> List[WatchRule]:
        """Kayıtlı tüm takip kurallarını listeler."""
        rows = self._conn.execute("SELECT * FROM watch_rules ORDER BY name ASC").fetchall()
        return [
            WatchRule(
                name=r["name"],
                keywords=json.loads(r["keywords_json"]),
                match=r["match_mode"],
                mevzuat_turu=r["mevzuat_turu"],
                categories=json.loads(r["categories_json"]),
                notifications=json.loads(r["notifications_json"]),
                enabled=bool(r["enabled"]),
            )
            for r in rows
        ]

    def remove_rule(self, name: str) -> bool:
        """Belirtilen takip kuralını siler."""
        with self._conn:
            cur = self._conn.execute("DELETE FROM watch_rules WHERE name = ?", (name,))
            return cur.rowcount > 0

    def install_preset(self, preset_name: str) -> WatchRule:
        """Hazır sektörel takip paketini kurar."""
        key = preset_name.strip().lower()
        if key not in SECTOR_PRESETS:
            available = ", ".join(sorted(SECTOR_PRESETS.keys()))
            raise ValueError(f"Bilinmeyen sektör paketi: '{preset_name}'. Mevcut paketler: {available}")
        return self.add_rule(SECTOR_PRESETS[key])

    def has_delivered(self, rule_name: str, document_id: str, channel: str) -> bool:
        """Aynı (kural, belge, kanal) için başarılı bildirim yapılıp yapılmadığını kontrol eder."""
        row = self._conn.execute(
            """
            SELECT status FROM watch_deliveries
            WHERE rule_name = ? AND document_id = ? AND channel = ?
            """,
            (rule_name, document_id, channel),
        ).fetchone()
        return bool(row and row["status"] == "SENT")

    def record_delivery(
        self,
        rule_name: str,
        document_id: str,
        channel: str,
        status: str,
        *,
        attempts: int = 1,
        error: Optional[str] = None,
    ) -> None:
        """Bildirim gönderim sonucunu deduplication tablosuna kaydeder."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO watch_deliveries(rule_name, document_id, channel, status, attempts, error, delivered_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rule_name, document_id, channel) DO UPDATE SET
                    status = excluded.status,
                    attempts = watch_deliveries.attempts + excluded.attempts,
                    error = excluded.error,
                    delivered_at = excluded.delivered_at
                """,
                (rule_name, document_id, channel, status, attempts, error, utc_now_iso()),
            )

    def list_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Son bildirim gönderim geçmişini döner."""
        rows = self._conn.execute(
            """
            SELECT rule_name, document_id, channel, status, attempts, error, delivered_at
            FROM watch_deliveries ORDER BY id DESC LIMIT ?
            """,
            (max(1, limit),),
        ).fetchall()
        return [dict(r) for r in rows]


async def evaluate_and_notify(
    store: WatchStore,
    documents: Sequence[CanonicalDocument],
    *,
    notifiers: Optional[Dict[str, Any]] = None,
) -> WatchRunReport:
    """
    Verilen belgeleri kayıtlı kurallarla eşleştirir, mükerrer bildirimleri engeller
    ve yapılandırılmış kanallara bildirim gönderir.
    """
    rules = store.list_rules()
    report = WatchRunReport(checked_documents=len(documents))
    channel_map = notifiers or {}

    for doc in documents:
        for rule in rules:
            matched_kws = match_rule(rule, doc)
            if not matched_kws:
                continue

            match = WatchMatch(rule_name=rule.name, document=doc, matched_keywords=matched_kws)
            report.matches.append(match)
            report.matched_count += 1

            target_channels = rule.notifications or list(channel_map.keys())
            for ch in target_channels:
                notifier = channel_map.get(ch)
                if notifier is None:
                    continue
                if store.has_delivered(rule.name, doc.document_id, ch):
                    report.deduplicated_count += 1
                    continue
                ok, err = await notifier.send(match)
                if ok:
                    store.record_delivery(rule.name, doc.document_id, ch, "SENT")
                    report.delivered_count += 1
                else:
                    store.record_delivery(rule.name, doc.document_id, ch, "FAILED", error=err)
                    report.failed_deliveries += 1

    return report
