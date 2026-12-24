import datetime
from typing import List, Union
from pydantic import BaseModel, Field

from resmi_gazete_cli.scraper.client import ResmiGazeteClient
from resmi_gazete_cli.scraper.normalization import normalize_iso_date, validate_date_range
from .store import ArchiveStore


class ArchiveSyncReport(BaseModel):
    """Arşiv senkronizasyon / backfill işleminin özet raporu."""

    synced_dates: int = Field(0, description="Başarıyla işlenen gün sayısı")
    skipped_dates: int = Field(0, description="Checkpoint nedeniyle atlanan gün sayısı")
    issues_saved: int = Field(0, description="Kaydedilen toplam gazete sayısı (normal + mükerrer)")
    documents_saved: int = Field(0, description="Kaydedilen toplam belge sayısı")
    errors: List[str] = Field(default_factory=list, description="İşlem sırasında oluşan hatalar")


async def backfill_archive(
    client: ResmiGazeteClient,
    store: ArchiveStore,
    start_date: Union[str, datetime.date],
    end_date: Union[str, datetime.date],
    *,
    resume: bool = True,
    max_mukerrer: int = 5,
) -> ArchiveSyncReport:
    """
    Belirtilen tarih aralığındaki tüm Resmi Gazete sayılarını checkpoint desteğiyle
    yerel arşive indirir. `resume=True` iken tamamlanmış günler atlanır.

    Hatalı günler `FAILED` olarak işaretlenir. Bugün ve sonrası, yeni sayı veya mükerrer
    yayımlanabileceği için `PENDING` kalır; ikisi de sonraki çalıştırmada yeniden denenir.
    """
    start_iso = normalize_iso_date(start_date)
    end_iso = normalize_iso_date(end_date)
    validate_date_range(start_iso, end_iso)

    cur = datetime.date.fromisoformat(start_iso)
    end = datetime.date.fromisoformat(end_iso)
    today = datetime.date.today()
    report = ArchiveSyncReport()

    while cur <= end:
        day_iso = cur.isoformat()
        if resume and cur < today:
            cp = store.get_checkpoint(day_iso)
            if cp and cp.get("status") == "COMPLETED":
                report.skipped_dates += 1
                cur += datetime.timedelta(days=1)
                continue

        try:
            issues = await client.discover_issues(day_iso, max_mukerrer=max_mukerrer)
            day_docs = 0
            valid_issues = [g for g in issues if not g.error]
            for gazette in valid_issues:
                day_docs += store.upsert_gazette(gazette, issue_date_iso=day_iso)

            report.issues_saved += len(valid_issues)
            report.documents_saved += day_docs

            failures = [g.error for g in issues if g.error]
            if failures:
                error = "; ".join(failures)
                store.set_checkpoint(day_iso, "FAILED", issues_count=len(valid_issues), error=error)
                report.errors.append(f"{day_iso}: {error}")
            else:
                status = "COMPLETED" if cur < today else "PENDING"
                store.set_checkpoint(day_iso, status, issues_count=len(valid_issues))
                report.synced_dates += 1
        except Exception as exc:
            err_msg = f"{day_iso}: {exc}"
            store.set_checkpoint(day_iso, "FAILED", error=str(exc))
            report.errors.append(err_msg)

        cur += datetime.timedelta(days=1)

    return report


async def sync_archive(
    client: ResmiGazeteClient,
    store: ArchiveStore,
    *,
    days: int = 7,
    resume: bool = True,
    max_mukerrer: int = 5,
) -> ArchiveSyncReport:
    """Son `days` güne ait Resmi Gazete sayılarını yerel arşive senkronize eder."""
    if days < 1:
        raise ValueError("days parametresi en az 1 olmalıdır.")
    today = datetime.date.today()
    start = today - datetime.timedelta(days=days - 1)
    return await backfill_archive(
        client,
        store,
        start,
        today,
        resume=resume,
        max_mukerrer=max_mukerrer,
    )
