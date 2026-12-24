import datetime
import json
import pytest
import httpx
from click.testing import CliRunner

from resmi_gazete_cli.cli.main import cli
from resmi_gazete_cli.scraper.client import ResmiGazeteClient
from resmi_gazete_cli.scraper.models import (
    DailyGazette,
    FetchStatus,
    GazetteItem,
    SearchResultItem,
)
from resmi_gazete_cli.storage import ArchiveStore, backfill_archive


def test_archive_wal_migrations_and_deduplication(tmp_path):
    """WAL modu, idempotent migrations ve daily/search arası çift kayıt önleme (DATA-01, DATA-02)."""
    db_file = tmp_path / "archive.db"
    with ArchiveStore(db_file) as store:
        journal = store._conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert journal.lower() == "wal"
        # İkinci migrate çağrısı yeni geçiş uygulamamalı
        assert store.migrate() == []

        item = GazetteItem(
            tarih="18.11.2026",
            sayi="33434",
            bolum="YÜRÜTME VE İDARE BÖLÜMÜ",
            alt_kategori="YÖNETMELİKLER",
            kategori="YÜRÜTME VE İDARE BÖLÜMÜ / YÖNETMELİKLER",
            baslik="Bankacılık İşlemleri Yönetmeliği",
            link="https://resmigazete.gov.tr/eskiler/2026/11/20261118-1.htm",
        )
        gazette = DailyGazette(tarih="18 Kasım 2026", sayi="33434", items=[item])
        store.upsert_gazette(gazette, issue_date_iso="2026-11-18")

        # Aynı belge search üzerinden geldiğinde tekil kayıt kalmalı
        search_item = SearchResultItem(
            konu="Bankacılık İşlemleri Yönetmeliği",
            mevzuat_adi="YÖNETMELİKLER",
            resmi_gazete_sayisi=33434,
            tarih="18.11.2026",
            url="https://resmigazete.gov.tr/eskiler/2026/11/20261118-1.htm",
        )
        store.upsert_document(search_item.to_canonical(), issue_date_iso="2026-11-18")

        status = store.get_status()
        assert status["schema_version"] == 2
        assert status["documents_count"] == 1
        assert status["issues_count"] == 1


def test_archive_snapshots_and_turkish_fts5_search(tmp_path):
    """Content snapshot tekilleştirme ve Türkçe karakter toleranslı FTS5 arama (DATA-05, DATA-06)."""
    db_file = tmp_path / "archive.db"
    with ArchiveStore(db_file) as store:
        item1 = GazetteItem(
            tarih="18.11.2026",
            sayi="33434",
            kategori="YÖNETMELİKLER",
            baslik="Kişisel Verilerin Korunması Yönetmeliği",
            link="https://resmigazete.gov.tr/eskiler/2026/11/kvkk.htm",
        )
        item2 = GazetteItem(
            tarih="19.11.2026",
            sayi="33435",
            kategori="TEBLİĞLER",
            baslik="Bankacılık ve Elektronik Para Tebliği",
            link="https://resmigazete.gov.tr/eskiler/2026/11/bddk.htm",
        )
        doc1_id = store.upsert_document(item1.to_canonical(), issue_date_iso="2026-11-18")
        store.upsert_document(item2.to_canonical(), issue_date_iso="2026-11-19")

        # Snapshot kaydet ve aynı içeriği tekrar kaydet (tekilleştirme)
        raw = b"<html><body>Veri guvenligi ve acik riza ilkeleri</body></html>"
        sha1 = store.save_snapshot(doc1_id, raw, text_content="Veri güvenliği ve açık rıza ilkeleri")
        sha2 = store.save_snapshot(doc1_id, raw, text_content="Veri güvenliği ve açık rıza ilkeleri")
        assert sha1 == sha2
        assert store.get_status()["snapshots_count"] == 1

        # Türkçe ASCII toleranslı arama: "kisisel" -> "Kişisel"
        res_tr = store.search_fts("kisisel AND guvenligi")
        assert res_tr.status == FetchStatus.SUCCESS
        assert res_tr.total_count == 1
        assert "Kişisel Verilerin" in res_tr.results[0].konu

        # Tarih aralığı filtresi
        res_date = store.search_fts("bankacilik", baslangic_tarihi="2026-11-19", bitis_tarihi="2026-11-19")
        assert res_date.total_count == 1
        assert "Bankacılık" in res_date.results[0].konu

        # Ters tarih aralığı reddedilmeli
        bad_range = store.search_fts("bankacilik", baslangic_tarihi="2026-11-20", bitis_tarihi="2026-11-10")
        assert bad_range.status == FetchStatus.INVALID_INPUT


@pytest.mark.asyncio
async def test_backfill_archive_with_checkpoint_resume(tmp_path):
    """Tarih aralığı backfill ve checkpoint üzerinden kaldığı yerden devam etme (DATA-03, DATA-04)."""
    html_day = (
        '<div class="tarih">{day} Kasım 2026 Tarihli ve 33434 Sayılı Resmî Gazete</div>'
        '<div class="html-content"><div class="fihrist-item"><a href="/a.htm">Test Kararı</a></div></div>'
    )
    calls = {"count": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if "mukerrer=" in str(req.url):
            return httpx.Response(404)
        return httpx.Response(200, text=html_day.format(day=req.url.params["tarih"][-2:]))

    transport = httpx.MockTransport(handler)
    db_file = tmp_path / "archive.db"

    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        with ArchiveStore(db_file) as store:
            report1 = await backfill_archive(client, store, "2026-11-18", "2026-11-19", resume=True)
            assert report1.synced_dates == 2
            assert report1.skipped_dates == 0
            assert report1.issues_saved == 2
            first_calls = calls["count"]

            # Aynı aralık resume=True ile çalıştırıldığında tamamlanmış günler atlanmalı
            report2 = await backfill_archive(client, store, "2026-11-18", "2026-11-19", resume=True)
            assert report2.synced_dates == 0
            assert report2.skipped_dates == 2
            assert calls["count"] == first_calls


@pytest.mark.asyncio
async def test_backfill_records_source_failure_and_retries(tmp_path):
    """Kaynağa ulaşılamayan gün FAILED olmalı, raporlanmalı ve sonraki çalıştırmada yeniden denenmeli."""
    html_day = (
        '<div class="tarih">18 Kasım 2026 Tarihli ve 33434 Sayılı Resmî Gazete</div>'
        '<div class="html-content"><div class="fihrist-item"><a href="/a.htm">Test Kararı</a></div></div>'
    )
    source = {"up": False}
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, text=html_day) if source["up"] else httpx.Response(503)
    )
    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        with ArchiveStore(tmp_path / "archive.db") as store:
            report = await backfill_archive(client, store, "2026-11-18", "2026-11-18")
            assert report.synced_dates == 0
            assert len(report.errors) == 1
            assert report.errors[0].startswith("2026-11-18: ")
            checkpoint = store.get_checkpoint("2026-11-18")
            assert checkpoint["status"] == "FAILED"
            assert checkpoint["error"]

            source["up"] = True
            report = await backfill_archive(client, store, "2026-11-18", "2026-11-18")
            assert (report.synced_dates, report.issues_saved, report.errors) == (1, 1, [])
            assert store.get_checkpoint("2026-11-18")["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_backfill_keeps_saved_issue_when_mukerrer_fails(tmp_path):
    """Mükerrer denetimi başarısızsa normal sayı kaydedilmeli, gün yine de FAILED olmalı."""
    html_day = (
        '<div class="tarih">18 Kasım 2026 Tarihli ve 33434 Sayılı Resmî Gazete</div>'
        '<div class="html-content"><div class="fihrist-item"><a href="/a.htm">Test Kararı</a></div></div>'
    )
    transport = httpx.MockTransport(
        lambda req: httpx.Response(503) if "mukerrer=" in str(req.url) else httpx.Response(200, text=html_day)
    )
    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        with ArchiveStore(tmp_path / "archive.db") as store:
            report = await backfill_archive(client, store, "2026-11-18", "2026-11-18")
            assert report.issues_saved == 1
            assert len(report.errors) == 1
            assert store.get_checkpoint("2026-11-18")["status"] == "FAILED"


@pytest.mark.asyncio
async def test_backfill_unpublished_past_day_completes_but_today_is_retried(tmp_path):
    """Yayımlanmamış geçmiş gün tamamlanmış sayılmalı, bugün ise her seferinde yeniden denenmeli."""
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text='<div class="html-content"></div>'))
    today = datetime.date.today()
    yesterday = today - datetime.timedelta(days=1)

    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        with ArchiveStore(tmp_path / "archive.db") as store:
            report = await backfill_archive(client, store, yesterday, today)
            assert report.errors == []
            assert store.get_checkpoint(yesterday.isoformat())["status"] == "COMPLETED"
            assert store.get_checkpoint(today.isoformat())["status"] == "PENDING"

            # Eski sürümün bugün için yazdığı COMPLETED kaydı da atlamaya yol açmamalı
            store.set_checkpoint(today.isoformat(), "COMPLETED")
            report = await backfill_archive(client, store, yesterday, today)
            assert (report.skipped_dates, report.synced_dates) == (1, 1)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("teblig", "tebliğ"),
        ("TEBLİĞ", "tebliğ"),
        ("tebliğler", "tebliğ"),
        ("0500", "tebliğ"),
        ("yonetmelik", "yönetmelik"),
        ("YÖNETMELİKLER", "yönetmelik"),
        ("cb-karar", "cb karar"),
        ("cumhurbaskani-karari", "cb karar"),
        ("cb-kararname", "cb kararname"),
        ("andlaşma", "andlaşma"),
    ],
)
def test_offline_category_filter_is_turkish_aware(tmp_path, value, expected):
    """Çevrimdışı -t filtresi Türkçe kategorileri, takma adları ve resmi kodları eşleştirmeli."""
    prefix = "YÜRÜTME VE İDARE BÖLÜMÜ / "
    documents = {
        "tebliğ": prefix + "TEBLİĞ",
        "yönetmelik": prefix + "YÖNETMELİKLER",
        "cb karar": prefix + "CUMHURBAŞKANI KARARLARI",
        "cb kararname": prefix + "CUMHURBAŞKANLIĞI KARARNAMESİ",
        "andlaşma": prefix + "MİLLETLERARASI ANDLAŞMA",
    }
    db_file = tmp_path / "archive.db"
    with ArchiveStore(db_file) as store:
        for baslik, kategori in documents.items():
            item = GazetteItem(baslik=baslik, kategori=kategori, tarih="18.11.2026", sayi="33434")
            store.upsert_document(item.to_canonical(), issue_date_iso="2026-11-18")

    res = CliRunner().invoke(cli, ["search", "--offline", "-t", value, "--db", str(db_file), "-f", "json"])
    assert res.exit_code == 0
    assert [r["konu"] for r in json.loads(res.output)["results"]] == [expected]


@pytest.mark.asyncio
async def test_backfill_does_not_archive_issue_of_another_date(tmp_path):
    """Kaynak istenen gün yerine başka günün sayısını döndürürse arşive hiçbir belge yazılmamalı."""
    html_day = (
        '<div class="tarih">18 Kasım 2026 Tarihli ve 33434 Sayılı Resmî Gazete</div>'
        '<div class="html-content"><div class="fihrist-item"><a href="/a.htm">Test Kararı</a></div></div>'
    )
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=html_day))
    async with ResmiGazeteClient(max_retries=0, transport=transport) as client:
        with ArchiveStore(tmp_path / "archive.db") as store:
            report = await backfill_archive(client, store, "2026-11-19", "2026-11-19")
            assert (report.issues_saved, report.errors) == (0, [])
            assert store.get_status()["documents_count"] == 0


def test_archive_verify_repair_and_jsonl_export(tmp_path):
    """Bütünlük doğrulama, FTS onarım ve atomik JSONL dışa aktarımı (DATA-04, DATA-08)."""
    db_file = tmp_path / "archive.db"
    out_jsonl = tmp_path / "export.jsonl"

    with ArchiveStore(db_file) as store:
        item = GazetteItem(
            tarih="18.11.2026",
            sayi="33434",
            baslik="Örnek Yönetmelik",
            link="https://resmigazete.gov.tr/eskiler/ornek.htm",
        )
        store.upsert_document(item.to_canonical(), issue_date_iso="2026-11-18")
        assert store.verify()["ok"] is True

        # FTS tablosunu kasten boz -> verify False dönmeli, repair düzeltmeli
        with store._conn:
            store._conn.execute("DELETE FROM documents_fts")
        assert store.verify()["ok"] is False

        repaired = store.repair()
        assert repaired["rebuilt_count"] == 1
        assert repaired["verify"]["ok"] is True

        # JSONL dışa aktarım
        exported = store.export_jsonl(out_jsonl)
        assert exported == 1
        lines = out_jsonl.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 1
        record = json.loads(lines[0])
        assert record["baslik"] == "Örnek Yönetmelik"


def test_cli_offline_search_and_archive_commands(tmp_path):
    """CLI --offline arama ve archive status/verify/repair/export komutları (DATA-07, DATA-08)."""
    db_file = tmp_path / "cli_archive.db"
    export_file = tmp_path / "out.jsonl"

    with ArchiveStore(db_file) as store:
        item = GazetteItem(
            tarih="18.11.2026",
            sayi="33434",
            kategori="TEBLİĞLER",
            baslik="Elektronik Para Kuruluşları Tebliği",
            link="https://resmigazete.gov.tr/eskiler/epara.htm",
        )
        store.upsert_document(item.to_canonical(), issue_date_iso="2026-11-18")

    runner = CliRunner()

    res_search = runner.invoke(
        cli, ["search", "-k", "elektronik para", "--offline", "--db", str(db_file), "-f", "json"]
    )
    assert res_search.exit_code == 0
    payload = json.loads(res_search.output)
    assert payload["total_count"] == 1
    assert "Elektronik Para" in payload["results"][0]["konu"]

    res_status = runner.invoke(cli, ["archive", "status", "--db", str(db_file)])
    assert res_status.exit_code == 0
    assert json.loads(res_status.output)["documents_count"] == 1

    res_verify = runner.invoke(cli, ["archive", "verify", "--db", str(db_file)])
    assert res_verify.exit_code == 0
    assert json.loads(res_verify.output)["ok"] is True

    res_export = runner.invoke(
        cli, ["archive", "export", "-o", str(export_file), "-f", "jsonl", "--db", str(db_file)]
    )
    assert res_export.exit_code == 0
    assert json.loads(res_export.output)["exported"] == 1
    assert export_file.exists()
