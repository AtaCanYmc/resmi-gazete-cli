import json
import pathlib
from unittest.mock import AsyncMock, patch
import pytest
from click.testing import CliRunner

from resmi_gazete_cli.cli.main import cli
from resmi_gazete_cli.mcp.server import (
    get_archive_status,
    list_gazette_issues,
    resource_archive_status,
    resource_watchlists,
)
from resmi_gazete_cli.scraper.models import (
    DailyGazette,
    DocumentDownloadResult,
    FetchStatus,
    GazetteDocument,
    GazetteItem,
)


def test_cli_today_issues_read_download(tmp_path):
    """CLI v2 today, issues, read ve download komutlarının testi (DX-01)."""
    runner = CliRunner()
    mock_gazette = DailyGazette(
        tarih="18 Kasım 2026",
        sayi="33434",
        items=[GazetteItem(baslik="Test Kararı", link="https://resmigazete.gov.tr/a.htm")],
    )

    with patch("resmi_gazete_cli.scraper.client.ResmiGazeteClient.get_todays_gazette", new_callable=AsyncMock) as m:
        m.return_value = mock_gazette
        res = runner.invoke(cli, ["today", "-j"])
        assert res.exit_code == 0
        assert json.loads(res.output)["sayi"] == "33434"

    with patch("resmi_gazete_cli.scraper.client.ResmiGazeteClient.discover_issues", new_callable=AsyncMock) as m:
        m.return_value = [mock_gazette]
        res = runner.invoke(cli, ["issues", "-d", "18.11.2026", "-j"])
        assert res.exit_code == 0
        data = json.loads(res.output)
        assert len(data) == 1
        assert data[0]["item_count"] == 1

    mock_doc = GazetteDocument(
        url="https://resmigazete.gov.tr/a.htm",
        content_type="text/html",
        icerik="Madde 1 - Deneme",
        status=FetchStatus.SUCCESS,
    )
    with patch("resmi_gazete_cli.scraper.client.ResmiGazeteClient.get_document_content", new_callable=AsyncMock) as m:
        m.return_value = mock_doc
        res = runner.invoke(cli, ["read", "https://resmigazete.gov.tr/a.htm"])
        assert res.exit_code == 0
        assert "Madde 1 - Deneme" in res.output

    mock_dl = DocumentDownloadResult(
        url="https://resmigazete.gov.tr/a.htm",
        saved_path=str(tmp_path / "a.htm"),
        status=FetchStatus.SUCCESS,
    )
    with patch("resmi_gazete_cli.scraper.client.ResmiGazeteClient.download_document", new_callable=AsyncMock) as m:
        m.return_value = mock_dl
        res = runner.invoke(cli, ["download", "https://resmigazete.gov.tr/a.htm", "-o", str(tmp_path)])
        assert res.exit_code == 0
        assert json.loads(res.output)["status"] == "SUCCESS"


def test_cli_doctor_and_completion(tmp_path):
    """CLI doctor ve shell completion (bash/zsh/fish) komutlarının testi (DX-06, DX-07)."""
    runner = CliRunner()
    db_file = tmp_path / "doc_archive.db"

    res_doc = runner.invoke(cli, ["doctor", "--db", str(db_file), "-j"])
    assert res_doc.exit_code == 0
    report = json.loads(res_doc.output)
    assert "version" in report
    assert "optional_extras" in report
    assert report["archive_integrity"]["ok"] is True

    res_text = runner.invoke(cli, ["doctor", "--db", str(db_file)])
    assert res_text.exit_code == 0
    for name in ("mcp", "pdf", "tui", "parquet"):
        assert f"extra[{name}]" in res_text.output

    for shell in ("bash", "zsh", "fish"):
        res_comp = runner.invoke(cli, ["completion", shell])
        assert res_comp.exit_code == 0
        assert "_RGAZETE_COMPLETE" in res_comp.output


def test_cli_issues_reports_incomplete_mukerrer_scan():
    """Mükerrer denetimi hata verirse bulunan sayılar listelenmeli ve komut 1 ile çıkmalı."""
    found = [
        DailyGazette(tarih="18 Kasım 2026", sayi="33434"),
        DailyGazette(status=FetchStatus.SOURCE_UNAVAILABLE, error="Bağlantı hatası"),
    ]
    with patch("resmi_gazete_cli.scraper.client.ResmiGazeteClient.discover_issues", new_callable=AsyncMock) as m:
        m.return_value = found
        res = CliRunner().invoke(cli, ["issues", "-d", "18.11.2026"])
    assert res.exit_code == 1
    assert "33434" in res.output
    assert "Bağlantı hatası" in res.output
    assert "2." not in res.output


def test_tui_missing_textual_exits_gracefully(monkeypatch, tmp_path):
    """textual paketi kurulu değilken rgazete tui komutunun açıklayıcı hata ile çıkması (DX-02)."""
    import resmi_gazete_cli.tui.app as tui_app

    def fake_run_tui(db_path=None):
        raise ImportError("pip install 'resmi-gazete-cli[tui]'")

    monkeypatch.setattr(tui_app, "run_tui", fake_run_tui)
    monkeypatch.setattr("resmi_gazete_cli.tui.run_tui", fake_run_tui)

    runner = CliRunner()
    res = runner.invoke(cli, ["tui", "--db", str(tmp_path / "a.db")])
    assert res.exit_code == 1
    assert "resmi-gazete-cli[tui]" in res.output


@pytest.mark.asyncio
async def test_mcp_v2_tools_and_resources(tmp_path):
    """MCP v2 list_gazette_issues, get_archive_status ve resource'ların yapısal JSON dönmesi (DX-03, DX-04)."""
    mock_gazette = DailyGazette(
        tarih="18 Kasım 2026",
        sayi="33434",
        items=[GazetteItem(baslik="Test Kararı")],
    )
    with patch("resmi_gazete_cli.scraper.client.ResmiGazeteClient.discover_issues", new_callable=AsyncMock) as m:
        m.return_value = [mock_gazette]
        out = await list_gazette_issues("18.11.2026")
        parsed = json.loads(out)
        assert len(parsed) == 1
        assert parsed[0]["sayi"] == "33434"

    arch_out = await get_archive_status(str(tmp_path / "mcp_arch.db"))
    arch_data = json.loads(arch_out)
    assert arch_data["verify"]["ok"] is True

    res_arch = await resource_archive_status()
    assert "status" in json.loads(res_arch)

    res_wl = await resource_watchlists()
    assert isinstance(json.loads(res_wl), list)


def test_dockerfile_exists_with_rgazete_entrypoint():
    """Dockerfile dosyasının mevcut ve rgazete entrypoint'ine sahip olması (DX-05)."""
    dockerfile = pathlib.Path(__file__).resolve().parent.parent / "Dockerfile"
    assert dockerfile.exists()
    content = dockerfile.read_text(encoding="utf-8")
    assert 'ENTRYPOINT ["rgazete"]' in content
