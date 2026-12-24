import json
import os
import pathlib
import re
import sqlite3
import tempfile
from typing import Any, Dict, List, Optional, Tuple, Union

from resmi_gazete_cli.scraper.documents import compute_sha256, utc_now_iso
from resmi_gazete_cli.scraper.models import (
    CanonicalDocument,
    DailyGazette,
    FetchStatus,
    SearchResponse,
    SearchResultItem,
)
from resmi_gazete_cli.scraper.normalization import (
    MEVZUAT_CATEGORY_STEMS,
    resolve_mevzuat_turu,
    safe_iso_date,
    tr_lower,
    validate_date_range,
)

DEFAULT_ARCHIVE_PATH = pathlib.Path.home() / ".resmi-gazete-cli" / "archive.db"

_TR_FOLD_MAP = str.maketrans({"ğ": "g", "ü": "u", "ş": "s", "ı": "i", "ö": "o", "ç": "c"})


def normalize_fts_text(text: str) -> str:
    """Türkçe karakter duyarlı ve toleranslı FTS5 indeksleme/sorgulama metni üretir."""
    if not text:
        return ""
    lowered = tr_lower(text)
    return lowered.translate(_TR_FOLD_MAP)


def normalize_fts_query(query: str) -> str:
    """FTS5 sorgusundaki Türkçe karakterleri normalize ederken AND/OR/NOT operatörlerini korur."""
    if not query or not query.strip():
        return ""

    def _replace_token(match: re.Match) -> str:
        token = match.group(0)
        if token in ("AND", "OR", "NOT"):
            return token
        return normalize_fts_text(token)

    return re.sub(r"[A-Za-zÇĞİÖŞÜçğıöşü0-9_]+", _replace_token, query.strip())


MIGRATIONS: List[Tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS issues (
            issue_key TEXT PRIMARY KEY,
            issue_date TEXT,
            sayi TEXT,
            mukerrer INTEGER NOT NULL DEFAULT 0,
            mukerrer_no TEXT,
            item_count INTEGER NOT NULL DEFAULT 0,
            fetched_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS documents (
            document_id TEXT PRIMARY KEY,
            baslik TEXT NOT NULL,
            tarih TEXT,
            issue_date TEXT,
            sayi TEXT,
            mukerrer INTEGER NOT NULL DEFAULT 0,
            mukerrer_no TEXT,
            bolum TEXT,
            alt_kategori TEXT,
            kategori TEXT,
            mevzuat_adi TEXT,
            kanun_karar_no TEXT,
            url TEXT,
            source TEXT NOT NULL DEFAULT 'daily',
            body_text TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_documents_issue_date ON documents(issue_date);
        CREATE INDEX IF NOT EXISTS idx_documents_sayi ON documents(sayi);

        CREATE TABLE IF NOT EXISTS document_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            content_type TEXT NOT NULL DEFAULT 'text/html',
            encoding TEXT,
            source_url TEXT,
            raw_content BLOB,
            text_content TEXT NOT NULL DEFAULT '',
            fetched_at TEXT NOT NULL,
            UNIQUE(document_id, sha256),
            FOREIGN KEY(document_id) REFERENCES documents(document_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS sync_checkpoints (
            issue_date TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            issues_count INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        2,
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
            document_id UNINDEXED,
            baslik_norm,
            body_norm,
            kategori_norm,
            tokenize='unicode61'
        );
        """,
    ),
]


class ArchiveStore:
    """SQLite WAL + FTS5 tabanlı kalıcı Resmi Gazete mevzuat arşivi."""

    def __init__(self, db_path: Union[str, os.PathLike] = DEFAULT_ARCHIVE_PATH):
        self.db_path = pathlib.Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.create_function("normalize_tr", 1, normalize_fts_text, deterministic=True)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self.migrate()

    def close(self) -> None:
        """Veritabanı bağlantısını kapatır."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "ArchiveStore":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def migrate(self) -> List[int]:
        """Uygulanmamış şema geçişlerini sırayla ve idempotent olarak uygular."""
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            );
            """
        )
        rows = self._conn.execute("SELECT version FROM schema_migrations").fetchall()
        applied = {int(r["version"]) for r in rows}
        newly_applied: List[int] = []

        for version, sql_script in MIGRATIONS:
            if version in applied:
                continue
            with self._conn:
                self._conn.executescript(sql_script)
                self._conn.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (version, utc_now_iso()),
                )
            newly_applied.append(version)

        return newly_applied

    def _upsert_fts_row(self, document_id: str, baslik: str, body_text: str, kategori: str) -> None:
        self._conn.execute("DELETE FROM documents_fts WHERE document_id = ?", (document_id,))
        self._conn.execute(
            """
            INSERT INTO documents_fts(document_id, baslik_norm, body_norm, kategori_norm)
            VALUES (?, ?, ?, ?)
            """,
            (
                document_id,
                normalize_fts_text(baslik),
                normalize_fts_text(body_text),
                normalize_fts_text(kategori),
            ),
        )

    def upsert_document(
        self,
        doc: CanonicalDocument,
        *,
        issue_date_iso: Optional[str] = None,
        body_text: str = "",
    ) -> str:
        """Tekil bir CanonicalDocument kaydını atomik olarak ekler veya günceller (çift kayıt önleme)."""
        resolved_iso = issue_date_iso
        if not resolved_iso and doc.tarih:
            try:
                resolved_iso = safe_iso_date(doc.tarih)
            except ValueError:
                resolved_iso = None

        now = utc_now_iso()
        with self._conn:
            existing = self._conn.execute(
                "SELECT body_text FROM documents WHERE document_id = ?",
                (doc.document_id,),
            ).fetchone()
            final_body = body_text if body_text else (existing["body_text"] if existing else "")

            self._conn.execute(
                """
                INSERT INTO documents (
                    document_id, baslik, tarih, issue_date, sayi, mukerrer, mukerrer_no,
                    bolum, alt_kategori, kategori, mevzuat_adi, kanun_karar_no,
                    url, source, body_text, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    baslik = excluded.baslik,
                    tarih = COALESCE(excluded.tarih, documents.tarih),
                    issue_date = COALESCE(excluded.issue_date, documents.issue_date),
                    sayi = COALESCE(excluded.sayi, documents.sayi),
                    mukerrer = excluded.mukerrer,
                    mukerrer_no = COALESCE(excluded.mukerrer_no, documents.mukerrer_no),
                    bolum = COALESCE(excluded.bolum, documents.bolum),
                    alt_kategori = COALESCE(excluded.alt_kategori, documents.alt_kategori),
                    kategori = COALESCE(excluded.kategori, documents.kategori),
                    mevzuat_adi = COALESCE(excluded.mevzuat_adi, documents.mevzuat_adi),
                    kanun_karar_no = COALESCE(excluded.kanun_karar_no, documents.kanun_karar_no),
                    url = COALESCE(excluded.url, documents.url),
                    body_text = CASE WHEN excluded.body_text != '' THEN excluded.body_text ELSE documents.body_text END,
                    updated_at = excluded.updated_at
                """,
                (
                    doc.document_id,
                    doc.baslik,
                    doc.tarih,
                    resolved_iso,
                    doc.sayi,
                    1 if doc.mukerrer else 0,
                    doc.mukerrer_no,
                    doc.bolum,
                    doc.alt_kategori,
                    doc.kategori,
                    doc.mevzuat_adi,
                    doc.kanun_karar_no,
                    doc.url,
                    doc.source,
                    final_body,
                    now,
                ),
            )
            cat_text = " ".join(filter(None, [doc.kategori, doc.bolum, doc.alt_kategori, doc.mevzuat_adi]))
            self._upsert_fts_row(doc.document_id, doc.baslik, final_body, cat_text)

        return doc.document_id

    def upsert_gazette(self, gazette: DailyGazette, *, issue_date_iso: Optional[str] = None) -> int:
        """Bir DailyGazette sayısını ve tüm maddelerini arşive atomik olarak kaydeder."""
        issue_key = f"{issue_date_iso or gazette.tarih or 'unknown'}|{gazette.sayi or ''}|{gazette.mukerrer_no or '0'}"
        now = utc_now_iso()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO issues(issue_key, issue_date, sayi, mukerrer, mukerrer_no, item_count, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(issue_key) DO UPDATE SET
                    item_count = excluded.item_count,
                    fetched_at = excluded.fetched_at
                """,
                (
                    issue_key,
                    issue_date_iso,
                    gazette.sayi,
                    1 if gazette.mukerrer else 0,
                    gazette.mukerrer_no,
                    len(gazette.items),
                    now,
                ),
            )

        saved = 0
        for item in gazette.items:
            canonical = item.to_canonical(mukerrer=gazette.mukerrer, mukerrer_no=gazette.mukerrer_no)
            self.upsert_document(canonical, issue_date_iso=issue_date_iso)
            saved += 1
        return saved

    def save_snapshot(
        self,
        document_id: str,
        raw_bytes: bytes,
        *,
        text_content: str = "",
        content_type: str = "text/html",
        encoding: Optional[str] = None,
        source_url: Optional[str] = None,
    ) -> str:
        """Ham ve ayrıştırılmış belge anlık görüntüsünü SHA-256 ile tekilleştirerek saklar."""
        sha = compute_sha256(raw_bytes)
        now = utc_now_iso()
        with self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO document_snapshots(
                    document_id, sha256, content_type, encoding, source_url, raw_content, text_content, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (document_id, sha, content_type, encoding, source_url, raw_bytes, text_content, now),
            )
            if text_content:
                self._conn.execute(
                    "UPDATE documents SET body_text = ?, updated_at = ? WHERE document_id = ?",
                    (text_content, now, document_id),
                )
                row = self._conn.execute(
                    "SELECT baslik, kategori, bolum, alt_kategori, mevzuat_adi FROM documents WHERE document_id = ?",
                    (document_id,),
                ).fetchone()
                if row:
                    cat_text = " ".join(
                        filter(None, [row["kategori"], row["bolum"], row["alt_kategori"], row["mevzuat_adi"]])
                    )
                    self._upsert_fts_row(document_id, row["baslik"], text_content, cat_text)
        return sha

    def get_checkpoint(self, issue_date_iso: str) -> Optional[Dict[str, Any]]:
        """Belirli bir tarih için arşivleme checkpoint kaydını döner."""
        row = self._conn.execute(
            "SELECT issue_date, status, issues_count, error, updated_at FROM sync_checkpoints WHERE issue_date = ?",
            (issue_date_iso,),
        ).fetchone()
        return dict(row) if row else None

    def set_checkpoint(
        self,
        issue_date_iso: str,
        status: str,
        *,
        issues_count: int = 0,
        error: Optional[str] = None,
    ) -> None:
        """Belirli bir tarih için checkpoint durumunu kaydeder."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO sync_checkpoints(issue_date, status, issues_count, error, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(issue_date) DO UPDATE SET
                    status = excluded.status,
                    issues_count = excluded.issues_count,
                    error = excluded.error,
                    updated_at = excluded.updated_at
                """,
                (issue_date_iso, status, issues_count, error, utc_now_iso()),
            )

    def search_fts(
        self,
        query: str = "",
        *,
        baslangic_tarihi: str = "",
        bitis_tarihi: str = "",
        sayi: str = "",
        mevzuat_adi: str = "",
        page: int = 1,
        page_size: int = 10,
    ) -> SearchResponse:
        """Yerel SQLite FTS5 indeksi üzerinde Türkçe normalizasyonlu ve BM25 sıralamalı çevrimdışı arama yapar."""
        try:
            start_iso = safe_iso_date(baslangic_tarihi)
            end_iso = safe_iso_date(bitis_tarihi)
            validate_date_range(start_iso, end_iso)
        except ValueError as exc:
            return SearchResponse(status=FetchStatus.INVALID_INPUT, error=str(exc))

        where_clauses: List[str] = []
        params: List[Any] = []

        if start_iso:
            where_clauses.append("d.issue_date >= ?")
            params.append(start_iso)
        if end_iso:
            where_clauses.append("d.issue_date <= ?")
            params.append(end_iso)
        if sayi:
            where_clauses.append("d.sayi = ?")
            params.append(str(sayi).strip())
        if mevzuat_adi:
            stem = MEVZUAT_CATEGORY_STEMS.get(resolve_mevzuat_turu(mevzuat_adi))
            where_clauses.append("instr(normalize_tr(COALESCE(d.mevzuat_adi, d.kategori, '')), ?) > 0")
            params.append(stem or normalize_fts_text(mevzuat_adi.strip()))

        norm_q = normalize_fts_query(query)
        offset = (max(1, page) - 1) * max(1, page_size)

        try:
            if norm_q:
                where_clauses.insert(0, "documents_fts MATCH ?")
                params.insert(0, norm_q)
                where_sql = " AND ".join(where_clauses)
                count_sql = (
                    f"SELECT COUNT(*) AS cnt FROM documents_fts f "
                    f"JOIN documents d ON d.document_id = f.document_id WHERE {where_sql}"
                )
                total_count = int(self._conn.execute(count_sql, params).fetchone()["cnt"])
                select_sql = (
                    f"SELECT d.*, bm25(documents_fts) AS rank FROM documents_fts f "
                    f"JOIN documents d ON d.document_id = f.document_id "
                    f"WHERE {where_sql} ORDER BY rank ASC, d.issue_date DESC LIMIT ? OFFSET ?"
                )
                rows = self._conn.execute(select_sql, [*params, page_size, offset]).fetchall()
            else:
                where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
                count_sql = f"SELECT COUNT(*) AS cnt FROM documents d {where_sql}"
                total_count = int(self._conn.execute(count_sql, params).fetchone()["cnt"])
                select_sql = (
                    f"SELECT d.* FROM documents d {where_sql} "
                    f"ORDER BY d.issue_date DESC, d.updated_at DESC LIMIT ? OFFSET ?"
                )
                rows = self._conn.execute(select_sql, [*params, page_size, offset]).fetchall()
        except sqlite3.OperationalError as exc:
            return SearchResponse(
                status=FetchStatus.INVALID_INPUT,
                error=f"Geçersiz FTS5 arama sorgusu: {exc}",
            )

        results = [
            SearchResultItem(
                konu=r["baslik"],
                mevzuat_adi=r["mevzuat_adi"] or r["kategori"],
                resmi_gazete_sayisi=r["sayi"],
                kanun_karar_no=r["kanun_karar_no"],
                tarih=r["tarih"] or r["issue_date"],
                mukerrer="EVET" if r["mukerrer"] else "HAYIR",
                mukerrer_sayisi=r["mukerrer_no"],
                url=r["url"],
            )
            for r in rows
        ]
        return SearchResponse(
            total_count=total_count,
            page=page,
            page_size=page_size,
            results=results,
            status=FetchStatus.SUCCESS,
        )

    def get_status(self) -> Dict[str, Any]:
        """Arşivin özet istatistiklerini ve şema sürümünü döner."""
        issues_count = int(self._conn.execute("SELECT COUNT(*) FROM issues").fetchone()[0])
        docs_count = int(self._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        snaps_count = int(self._conn.execute("SELECT COUNT(*) FROM document_snapshots").fetchone()[0])
        schema_ver = int(self._conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0])
        min_max = self._conn.execute("SELECT MIN(issue_date), MAX(issue_date) FROM documents").fetchone()
        return {
            "db_path": str(self.db_path),
            "schema_version": schema_ver,
            "issues_count": issues_count,
            "documents_count": docs_count,
            "snapshots_count": snaps_count,
            "earliest_date": min_max[0],
            "latest_date": min_max[1],
        }

    def verify(self) -> Dict[str, Any]:
        """SQLite bütünlük denetimi ve FTS indeks tutarlılığı kontrolü yapar."""
        integrity = self._conn.execute("PRAGMA integrity_check").fetchone()[0]
        docs_count = int(self._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        fts_count = int(self._conn.execute("SELECT COUNT(*) FROM documents_fts").fetchone()[0])
        ok = (integrity == "ok") and (docs_count == fts_count)
        return {
            "ok": ok,
            "integrity_check": integrity,
            "documents_count": docs_count,
            "fts_count": fts_count,
        }

    def repair(self) -> Dict[str, Any]:
        """FTS5 arama indeksini `documents` tablosundan sıfırdan yeniden inşa eder."""
        rows = self._conn.execute(
            "SELECT document_id, baslik, body_text, kategori, bolum, alt_kategori, mevzuat_adi FROM documents"
        ).fetchall()
        with self._conn:
            self._conn.execute("DELETE FROM documents_fts")
            for r in rows:
                cat_text = " ".join(filter(None, [r["kategori"], r["bolum"], r["alt_kategori"], r["mevzuat_adi"]]))
                self._upsert_fts_row(r["document_id"], r["baslik"], r["body_text"] or "", cat_text)
        return {"rebuilt_count": len(rows), "verify": self.verify()}

    def export_jsonl(self, output_path: Union[str, os.PathLike]) -> int:
        """Arşivdeki tüm belgeleri atomik olarak JSONL (JSON Lines) formatında dışa aktarır."""
        target = pathlib.Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = self._conn.execute("SELECT * FROM documents ORDER BY issue_date ASC, document_id ASC").fetchall()

        fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".rg_export_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                for r in rows:
                    handle.write(json.dumps(dict(r), ensure_ascii=False) + "\n")
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return len(rows)

    def export_parquet(self, output_path: Union[str, os.PathLike]) -> int:
        """Arşivdeki tüm belgeleri opsiyonel 'pyarrow' ile Parquet formatında dışa aktarır."""
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError as exc:
            raise ImportError(
                "Parquet dışa aktarımı için opsiyonel 'pyarrow' paketi gereklidir. Kurulum: pip install pyarrow"
            ) from exc

        rows = [
            dict(r)
            for r in self._conn.execute("SELECT * FROM documents ORDER BY issue_date ASC, document_id ASC").fetchall()
        ]
        target = pathlib.Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        table = pa.Table.from_pylist(rows) if rows else pa.table({"document_id": pa.array([], type=pa.string())})
        pq.write_table(table, str(target))
        return len(rows)
