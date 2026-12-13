import json
import xml.etree.ElementTree as ET
from unittest.mock import AsyncMock, patch
import pytest
import httpx
from click.testing import CliRunner

from resmi_gazete_cli.cli.main import cli
from resmi_gazete_cli.scraper.models import DailyGazette, GazetteItem
from resmi_gazete_cli.watch import (
    TelegramNotifier,
    WatchRule,
    WatchScheduler,
    WatchStore,
    WebhookNotifier,
    evaluate_and_notify,
    generate_atom_feed,
    generate_rss_feed,
    match_rule,
    parse_interval_seconds,
)


def _sample_doc(baslik="Bankacılık ve Elektronik Para Tebliği", kategori="TEBLİĞLER", link="https://resmigazete.gov.tr/a.htm"):
    return GazetteItem(
        tarih="18.11.2026",
        sayi="33434",
        kategori=kategori,
        baslik=baslik,
        link=link,
    ).to_canonical()


def test_match_rule_any_all_turkish_and_disabled():
    """Türkçe karakter toleranslı any/all kural eşleştirme ve mevzuat türü filtresi (WATCH-01)."""
    doc = _sample_doc()

    r_any = WatchRule(name="r1", keywords=["bankacilik", "enerji"], match="any")
    assert match_rule(r_any, doc) == ["bankacilik"]

    r_all_miss = WatchRule(name="r2", keywords=["bankacilik", "enerji"], match="all")
    assert match_rule(r_all_miss, doc) == []

    r_all_hit = WatchRule(name="r3", keywords=["bankacilik", "elektronik para"], match="all", mevzuat_turu="teblig")
    assert len(match_rule(r_all_hit, doc)) == 2

    r_disabled = WatchRule(name="r4", keywords=["bankacilik"], enabled=False)
    assert match_rule(r_disabled, doc) == []


@pytest.mark.asyncio
async def test_evaluate_and_notify_deduplication_and_retry(tmp_path):
    """Telegram/Webhook bildirim gönderimi, retry ve mükerrer bildirim engeli (WATCH-03, WATCH-04, WATCH-06)."""
    db_file = tmp_path / "watch.db"
    doc = _sample_doc()
    tg_calls = {"count": 0}
    wh_calls = {"count": 0}

    def tg_handler(req: httpx.Request) -> httpx.Response:
        tg_calls["count"] += 1
        if tg_calls["count"] == 1:
            return httpx.Response(500)
        return httpx.Response(200, json={"ok": True})

    def wh_handler(req: httpx.Request) -> httpx.Response:
        wh_calls["count"] += 1
        return httpx.Response(200, json={"status": "ok"})

    notifiers = {
        "telegram": TelegramNotifier("fake-token", "12345", max_retries=2, transport=httpx.MockTransport(tg_handler)),
        "webhook": WebhookNotifier("https://hooks.example.com/rg", max_retries=1, transport=httpx.MockTransport(wh_handler)),
    }

    with WatchStore(db_file) as store:
        store.add_rule(WatchRule(name="fintech", keywords=["elektronik para"], notifications=["telegram", "webhook"]))

        # İlk çalıştırma: Telegram 1. denemede 500 alıp 2. denemede başarılı olmalı
        rep1 = await evaluate_and_notify(store, [doc], notifiers=notifiers)
        assert rep1.matched_count == 1
        assert rep1.delivered_count == 2
        assert rep1.deduplicated_count == 0
        assert rep1.failed_deliveries == 0
        assert tg_calls["count"] == 2
        assert wh_calls["count"] == 1

        # İkinci çalıştırma: Aynı belge için mükerrer bildirim engellenmeli
        rep2 = await evaluate_and_notify(store, [doc], notifiers=notifiers)
        assert rep2.matched_count == 1
        assert rep2.delivered_count == 0
        assert rep2.deduplicated_count == 2
        assert tg_calls["count"] == 2
        assert wh_calls["count"] == 1
        assert len(store.list_history()) == 2


def test_rss_and_atom_feed_generation():
    """RSS 2.0 ve Atom 1.0 geçerli XML besleme üretimi (WATCH-05)."""
    docs = [_sample_doc()]

    rss_xml = generate_rss_feed(docs)
    rss_root = ET.fromstring(rss_xml)
    assert rss_root.tag == "rss"
    items = rss_root.findall("./channel/item")
    assert len(items) == 1
    assert items[0].find("title").text == docs[0].baslik

    atom_xml = generate_atom_feed(docs)
    atom_root = ET.fromstring(atom_xml)
    assert atom_root.tag.endswith("feed")
    entries = atom_root.findall("{http://www.w3.org/2005/Atom}entry")
    assert len(entries) == 1
    assert entries[0].find("{http://www.w3.org/2005/Atom}title").text == docs[0].baslik


@pytest.mark.asyncio
async def test_scheduler_istanbul_timezone_and_loop():
    """Europe/Istanbul zamanlayıcısı ve aralık çözümleme testi (WATCH-02)."""
    assert parse_interval_seconds("30m") == 1800
    assert parse_interval_seconds("2h") == 7200
    with pytest.raises(ValueError):
        parse_interval_seconds("0m")
    with pytest.raises(ValueError):
        parse_interval_seconds("invalid")

    sched = WatchScheduler(interval="15m", timezone="Europe/Istanbul")
    now = sched.now()
    assert str(now.tzinfo) == "Europe/Istanbul"
    assert (sched.next_run_at(now) - now).total_seconds() == 900

    ticks = {"n": 0}

    async def tick():
        ticks["n"] += 1

    async def fake_sleep(sec: float):
        assert sec == 900

    runs = await sched.run_loop(tick, max_iterations=3, sleep_fn=fake_sleep)
    assert runs == 3
    assert ticks["n"] == 3


def test_cli_watch_commands_and_presets(tmp_path):
    """CLI watch add/install/list/remove/feed komutları ve sektör paketleri (WATCH-01, WATCH-07)."""
    db_file = tmp_path / "cli_watch.db"
    runner = CliRunner()

    res_add = runner.invoke(cli, ["watch", "add", "vergi", "--name", "vergi-takip", "--db", str(db_file)])
    assert res_add.exit_code == 0

    res_preset = runner.invoke(cli, ["watch", "install", "banking", "--db", str(db_file)])
    assert res_preset.exit_code == 0
    assert "BDDK" in res_preset.output

    res_bad_preset = runner.invoke(cli, ["watch", "install", "unknown-sector", "--db", str(db_file)])
    assert res_bad_preset.exit_code == 1

    res_list = runner.invoke(cli, ["watch", "list", "--db", str(db_file)])
    assert res_list.exit_code == 0
    rules = json.loads(res_list.output)
    assert len(rules) == 2

    res_remove = runner.invoke(cli, ["watch", "remove", "vergi-takip", "--db", str(db_file)])
    assert res_remove.exit_code == 0

    mock_gazette = DailyGazette(
        tarih="18 Kasım 2026",
        sayi="33434",
        items=[GazetteItem(baslik="BDDK Kararı", link="https://resmigazete.gov.tr/bddk.htm")],
    )
    with patch("resmi_gazete_cli.scraper.client.ResmiGazeteClient.get_todays_gazette", new_callable=AsyncMock) as m:
        m.return_value = mock_gazette
        res_feed = runner.invoke(cli, ["watch", "feed", "--format", "rss"])
        assert res_feed.exit_code == 0
        assert "<rss version=\"2.0\">" in res_feed.output
        assert "BDDK Kararı" in res_feed.output
