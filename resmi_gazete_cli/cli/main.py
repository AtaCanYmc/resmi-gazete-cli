import asyncio
import importlib.util
import json
import platform
import sys
import click
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.markup import escape

from resmi_gazete_cli import __version__
from resmi_gazete_cli.scraper import ResmiGazeteClient, SearchCriteria, SearchResponse
from resmi_gazete_cli.scraper.normalization import (
    MEVZUAT_ALIASES,
    MUKERRER_ALIASES,
    resolve_mevzuat_turu,
    resolve_mukerrer,
    tr_lower,
)
from resmi_gazete_cli.storage import (
    ArchiveStore,
    DEFAULT_ARCHIVE_PATH,
    backfill_archive,
    sync_archive,
)
from resmi_gazete_cli.watch import (
    DEFAULT_WATCH_DB_PATH,
    WatchRule,
    WatchStore,
    evaluate_and_notify,
    generate_atom_feed,
    generate_rss_feed,
)

console = Console()
err_console = Console(stderr=True)


def render_search_markdown(response: SearchResponse) -> str:
    """Arama sonuçlarını Markdown tablosu olarak formatlar."""
    md_lines = [
        f"# Resmi Gazete Arama Sonuçları (Toplam: {response.total_count}, Sayfa: {response.page})\n",
        "| # | Tarih | Sayı | Mevzuat Türü | No | Başlık / Konu | Bağlantı |",
        "| :---: | :---: | :---: | :--- | :---: | :--- | :--- |"
    ]
    start_idx = (response.page - 1) * response.page_size
    for idx, item in enumerate(response.results, start=start_idx + 1):
        tarih_str = item.tarih or "-"
        sayi_str = str(item.resmi_gazete_sayisi or "-")
        tur_str = item.mevzuat_adi or "-"
        no_str = item.kanun_karar_no or "-"
        konu_str = item.konu.replace("|", "/")
        link_str = f"[Görüntüle]({item.url})" if item.url else "-"
        md_lines.append(f"| {idx} | {tarih_str} | {sayi_str} | {tur_str} | {no_str} | {konu_str} | {link_str} |")
    return "\n".join(md_lines)


def render_search_table(response: SearchResponse, filter_desc: str) -> None:
    """Arama sonuçlarını Rich terminal tablosu olarak ekrana basar."""
    safe_filter = escape(filter_desc)
    panel = Panel(
        f"[bold white]Resmi Gazete Arama Sonuçları[/bold white]\n"
        f"[dim]Filtreler: {safe_filter}[/dim]\n"
        f"[green]Toplam Bulunan Kayıt: {response.total_count}[/green] [dim](Sayfa {response.page})[/dim]",
        border_style="cyan",
        expand=False
    )
    console.print(panel)

    if not response.results:
        console.print("[yellow]Arama kriterlerine uygun sonuç bulunamadı.[/yellow]")
        return

    table = Table(show_header=True, header_style="bold cyan", expand=True)
    table.add_column("#", style="dim", width=4, justify="right")
    table.add_column("Tarih", style="yellow", width=12)
    table.add_column("Sayı", style="cyan", width=8)
    table.add_column("Tür", style="magenta", width=20)
    table.add_column("No", style="green", width=10)
    table.add_column("Başlık / Konu", style="white")
    table.add_column("Bağlantı", style="blue")

    start_idx = (response.page - 1) * response.page_size
    for idx, item in enumerate(response.results, start=start_idx + 1):
        table.add_row(
            str(idx),
            escape(item.tarih or "-"),
            escape(str(item.resmi_gazete_sayisi or "-")),
            escape(item.mevzuat_adi or "-"),
            escape(item.kanun_karar_no or "-"),
            escape(item.konu),
            escape(item.url or "-")
        )

    console.print(table)


@click.group(invoke_without_command=True)
@click.pass_context
@click.version_option(__version__, "-v", "--version", message="%(prog)s %(version)s")
def cli(ctx):
    """T.C. Resmi Gazete CLI aracı."""
    if ctx.invoked_subcommand is None:
        ctx.invoke(daily)


@cli.command()
@click.option(
    "-d", "--date",
    default=None,
    help="Görüntülenecek gazete tarihi (GG.AA.YYYY veya YYYY-MM-DD formatında). Varsayılan: Güncel sayı."
)
@click.option(
    "-m", "--mukerrer",
    default=None,
    type=int,
    help="Mükerrer sayısı (Örnek: 1 veya 2)."
)
@click.option(
    "-c", "--category",
    default=None,
    help="Belirli bir bölüme veya kategoriye göre filtrele (Örnek: Cumhurbaşkanı, Yönetmelik, Tebliğ, İlan)."
)
@click.option(
    "-j", "--json-output",
    is_flag=True,
    default=False,
    help="Sonuçları JSON formatında yazdırır."
)
@click.pass_context
def daily(ctx, date, mukerrer, category, json_output):
    """Günün veya belirtilen tarihteki Resmi Gazete içeriklerini listeler."""
    async def run_fetch():
        async with ResmiGazeteClient() as client:
            if date:
                return await client.get_gazette_by_date(date, mukerrer=mukerrer)
            return await client.get_todays_gazette()

    gazette = asyncio.run(run_fetch())

    if gazette.error:
        if json_output:
            click.echo(json.dumps({"error": gazette.error, "status": gazette.status.value}, ensure_ascii=False, indent=2))
        else:
            err_console.print(f"[bold red]Hata:[/bold red] {escape(gazette.error)}")
        ctx.exit(1)

    items = gazette.items
    if category:
        cat_query = tr_lower(category)
        items = [
            it for it in items
            if (it.kategori and cat_query in tr_lower(it.kategori)) or
               (it.bolum and cat_query in tr_lower(it.bolum)) or
               (it.alt_kategori and cat_query in tr_lower(it.alt_kategori)) or
               (cat_query in tr_lower(it.baslik))
        ]

    if json_output:
        output_data = {
            "tarih": gazette.tarih,
            "sayi": gazette.sayi,
            "mukerrer": gazette.mukerrer,
            "mukerrer_no": gazette.mukerrer_no,
            "status": gazette.status.value,
            "total_count": len(items),
            "items": [it.model_dump() for it in items]
        }
        click.echo(json.dumps(output_data, ensure_ascii=False, indent=2))
        return

    header_title = f"{gazette.tarih or 'Tarih Belirtilmemiş'} Tarihli ve {gazette.sayi or '-'} Sayılı Resmî Gazete"
    if gazette.mukerrer:
        header_title += f" ({gazette.mukerrer_no or 'Mükerrer'})"

    safe_header = escape(header_title)
    panel = Panel(
        f"[bold white]{safe_header}[/bold white]\n"
        f"[dim]Listelenen Karar ve İlan Sayısı: {len(items)}[/dim]",
        border_style="blue",
        expand=False
    )
    console.print(panel)

    if not items:
        console.print("[yellow]Filtreye uygun karar veya ilan bulunamadı.[/yellow]")
        return

    table = Table(show_header=True, header_style="bold cyan", expand=True)
    table.add_column("#", style="dim", width=4, justify="right")
    table.add_column("Bölüm / Kategori", style="magenta", width=32)
    table.add_column("Başlık", style="white")
    table.add_column("Bağlantı", style="blue")

    for idx, item in enumerate(items, 1):
        cat_display = item.kategori or item.bolum or "-"
        link_display = item.link or "-"
        table.add_row(
            str(idx),
            escape(cat_display),
            escape(item.baslik),
            escape(link_display)
        )

    console.print(table)


@cli.command()
@click.option("-k", "--kelime", default="", help="Aranacak anahtar kelime veya kelime öbeği.")
@click.option("-b", "--baslangic", default="", help="Başlangıç Tarihi (GG.AA.YYYY veya YYYY-MM-DD).")
@click.option("-e", "--bitis", default="", help="Bitiş Tarihi (GG.AA.YYYY veya YYYY-MM-DD).")
@click.option("-s", "--sayi", default="", help="Resmi Gazete sayısı.")
@click.option("-n", "--mevzuat-no", default="", help="Kanun veya Karar numarası.")
@click.option("-t", "--mevzuat-turu", default="", help="Mevzuat türü kodu veya takma adı (kanun, teblig, yonetmelik vb.).")
@click.option("-m", "--mukerrer", default="", help="Mükerrer filtresi ('hayir', 'evet', '1', '2' vb.).")
@click.option("-p", "--page", default=1, type=int, help="Sayfa numarası (varsayılan: 1).")
@click.option("-l", "--page-size", default=10, type=int, help="Sayfa başına sonuç sayısı (varsayılan: 10).")
@click.option(
    "-f", "--format", "output_format",
    type=click.Choice(["table", "json", "md"], case_sensitive=False),
    default="table",
    help="Çıktı formatı: 'table' (varsayılan), 'json' veya 'md' (Markdown)."
)
@click.option("--offline", is_flag=True, default=False, help="Yerel SQLite arşivi üzerinden çevrimdışı FTS5 araması yapar.")
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Yerel arşiv veritabanı yolu.")
@click.pass_context
def search(
    ctx,
    kelime,
    baslangic,
    bitis,
    sayi,
    mevzuat_no,
    mevzuat_turu,
    mukerrer,
    page,
    page_size,
    output_format,
    offline,
    db_path,
):
    """Resmi Gazete arama sisteminde (/Home/Filter) veya yerel arşivde (--offline) arama yapar."""
    resolved_tur = resolve_mevzuat_turu(mevzuat_turu)
    resolved_mukerrer = resolve_mukerrer(mukerrer)

    try:
        criteria = SearchCriteria(
            kelime=kelime,
            baslangic_tarihi=baslangic,
            bitis_tarihi=bitis,
            sayi=sayi,
            mevzuat_sayisi=mevzuat_no,
            mevzuat_turu=resolved_tur,
            mukerrer=resolved_mukerrer,
            page=page,
            page_size=page_size
        )
    except ValidationError as exc:
        err_msg = f"Geçersiz arama parametresi: {exc.errors()[0].get('msg', str(exc))}"
        if output_format.lower() == "json":
            click.echo(json.dumps({"error": err_msg, "status": "INVALID_INPUT"}, ensure_ascii=False, indent=2))
        else:
            err_console.print(f"[bold red]Parametre Hatası:[/bold red] {escape(err_msg)}")
        ctx.exit(1)

    if offline:
        with ArchiveStore(db_path) as store:
            response = store.search_fts(
                query=criteria.kelime or "",
                baslangic_tarihi=criteria.baslangic_tarihi or "",
                bitis_tarihi=criteria.bitis_tarihi or "",
                sayi=criteria.sayi or "",
                mevzuat_adi=mevzuat_turu,
                page=criteria.page,
                page_size=criteria.page_size,
            )
    else:
        async def run_search():
            async with ResmiGazeteClient() as client:
                return await client.search(criteria)

        response = asyncio.run(run_search())

    if response.error:
        if output_format.lower() == "json":
            click.echo(json.dumps({"error": response.error, "status": response.status.value}, ensure_ascii=False, indent=2))
        else:
            err_console.print(f"[bold red]Arama Hatası:[/bold red] {escape(response.error)}")
        ctx.exit(1)

    if output_format.lower() == "json":
        click.echo(json.dumps(response.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return

    if output_format.lower() == "md":
        click.echo(render_search_markdown(response))
        return

    filter_details = []
    if kelime:
        filter_details.append(f"Kelime: '{kelime}'")
    if baslangic or bitis:
        filter_details.append(f"Tarih: {baslangic or '...'} - {bitis or '...'}")
    if sayi:
        filter_details.append(f"Sayı: {sayi}")
    if resolved_tur:
        filter_details.append(f"Tür Kodu: {resolved_tur}")

    filter_desc = " | ".join(filter_details) if filter_details else "Tüm Kayıtlar"
    render_search_table(response, filter_desc)


@cli.group()
def archive():
    """Yerel SQLite Resmi Gazete arşivini yönetir (sync, backfill, status, verify, repair, export)."""
    pass


@archive.command("status")
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Yerel arşiv veritabanı yolu.")
def archive_status(db_path):
    """Arşiv istatistiklerini ve şema sürümünü JSON olarak yazdırır."""
    with ArchiveStore(db_path) as store:
        click.echo(json.dumps(store.get_status(), ensure_ascii=False, indent=2))


@archive.command("verify")
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Yerel arşiv veritabanı yolu.")
@click.pass_context
def archive_verify(ctx, db_path):
    """Arşiv veritabanı ve FTS5 indeks bütünlüğünü doğrular."""
    with ArchiveStore(db_path) as store:
        result = store.verify()
    click.echo(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        ctx.exit(1)


@archive.command("repair")
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Yerel arşiv veritabanı yolu.")
def archive_repair(db_path):
    """FTS5 arama indeksini belgeler tablosundan yeniden inşa eder."""
    with ArchiveStore(db_path) as store:
        result = store.repair()
    click.echo(json.dumps(result, ensure_ascii=False, indent=2))


@archive.command("sync")
@click.option("--days", default=7, type=int, help="Son kaç günün senkronize edileceği.")
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Yerel arşiv veritabanı yolu.")
@click.option("--no-resume", is_flag=True, default=False, help="Checkpoint kayıtlarını yoksayarak yeniden çeker.")
def archive_sync(days, db_path, no_resume):
    """Son N günün Resmi Gazete sayılarını yerel arşive indirir."""
    async def run_sync():
        async with ResmiGazeteClient() as client:
            with ArchiveStore(db_path) as store:
                return await sync_archive(client, store, days=days, resume=not no_resume)

    report = asyncio.run(run_sync())
    click.echo(json.dumps(report.model_dump(), ensure_ascii=False, indent=2))


@archive.command("backfill")
@click.option("--from", "start_date", required=True, help="Başlangıç tarihi (YYYY-MM-DD veya GG.AA.YYYY).")
@click.option("--to", "end_date", required=True, help="Bitiş tarihi (YYYY-MM-DD veya GG.AA.YYYY).")
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Yerel arşiv veritabanı yolu.")
@click.option("--no-resume", is_flag=True, default=False, help="Checkpoint kayıtlarını yoksayarak yeniden çeker.")
@click.pass_context
def archive_backfill(ctx, start_date, end_date, db_path, no_resume):
    """Belirtilen tarih aralığındaki tüm sayıları checkpoint desteğiyle arşivler."""
    async def run_backfill():
        async with ResmiGazeteClient() as client:
            with ArchiveStore(db_path) as store:
                return await backfill_archive(client, store, start_date, end_date, resume=not no_resume)

    try:
        report = asyncio.run(run_backfill())
    except ValueError as exc:
        err_console.print(f"[bold red]Tarih Hatası:[/bold red] {escape(str(exc))}")
        ctx.exit(1)
    click.echo(json.dumps(report.model_dump(), ensure_ascii=False, indent=2))


@archive.command("export")
@click.option("-o", "--output", "output_path", required=True, help="Hedef dosya yolu.")
@click.option(
    "-f", "--format", "export_format",
    type=click.Choice(["jsonl", "parquet"], case_sensitive=False),
    default="jsonl",
    help="Dışa aktarım formatı ('jsonl' veya 'parquet').",
)
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Yerel arşiv veritabanı yolu.")
@click.pass_context
def archive_export(ctx, output_path, export_format, db_path):
    """Arşivdeki belgeleri JSONL veya Parquet formatında dışa aktarır."""
    try:
        with ArchiveStore(db_path) as store:
            if export_format.lower() == "parquet":
                count = store.export_parquet(output_path)
            else:
                count = store.export_jsonl(output_path)
    except ImportError as exc:
        err_console.print(f"[bold red]Eksik Bağımlılık:[/bold red] {escape(str(exc))}")
        ctx.exit(1)
    click.echo(json.dumps({"exported": count, "output": output_path, "format": export_format.lower()}, ensure_ascii=False))


@cli.group()
def watch():
    """Otomatik mevzuat takibi, sektörel paketler ve RSS/Atom beslemelerini yönetir."""
    pass


@watch.command("add")
@click.argument("keyword")
@click.option("--name", default=None, help="Takip kuralı adı (varsayılan: anahtar kelime).")
@click.option("--type", "mevzuat_turu", default=None, help="Opsiyonel mevzuat türü filtresi (örn. teblig, yonetmelik).")
@click.option("--db", "db_path", default=str(DEFAULT_WATCH_DB_PATH), help="Watch veritabanı yolu.")
def watch_add(keyword, name, mevzuat_turu, db_path):
    """Yeni bir anahtar kelime takip kuralı ekler."""
    rule_name = (name or keyword).strip()
    rule = WatchRule(name=rule_name, keywords=[keyword.strip()], mevzuat_turu=mevzuat_turu)
    with WatchStore(db_path) as store:
        store.add_rule(rule)
    click.echo(json.dumps(rule.model_dump(), ensure_ascii=False, indent=2))


@watch.command("list")
@click.option("--db", "db_path", default=str(DEFAULT_WATCH_DB_PATH), help="Watch veritabanı yolu.")
def watch_list(db_path):
    """Kayıtlı tüm takip kurallarını JSON olarak listeler."""
    with WatchStore(db_path) as store:
        rules = [r.model_dump() for r in store.list_rules()]
    click.echo(json.dumps(rules, ensure_ascii=False, indent=2))


@watch.command("remove")
@click.argument("name")
@click.option("--db", "db_path", default=str(DEFAULT_WATCH_DB_PATH), help="Watch veritabanı yolu.")
@click.pass_context
def watch_remove(ctx, name, db_path):
    """Belirtilen takip kuralını siler."""
    with WatchStore(db_path) as store:
        removed = store.remove_rule(name)
    if not removed:
        err_console.print(f"[bold red]Hata:[/bold red] '{escape(name)}' adlı kural bulunamadı.")
        ctx.exit(1)
    click.echo(json.dumps({"removed": name}, ensure_ascii=False))


@watch.command("install")
@click.argument("preset")
@click.option("--db", "db_path", default=str(DEFAULT_WATCH_DB_PATH), help="Watch veritabanı yolu.")
@click.pass_context
def watch_install(ctx, preset, db_path):
    """Hazır sektörel takip paketini kurar (banking, tax, kvkk, legal, procurement, energy, hr, tech)."""
    try:
        with WatchStore(db_path) as store:
            rule = store.install_preset(preset)
    except ValueError as exc:
        err_console.print(f"[bold red]Hata:[/bold red] {escape(str(exc))}")
        ctx.exit(1)
    click.echo(json.dumps(rule.model_dump(), ensure_ascii=False, indent=2))


@watch.command("run")
@click.option("-d", "--date", default=None, help="Kontrol edilecek tarih (varsayılan: bugün).")
@click.option("--db", "db_path", default=str(DEFAULT_WATCH_DB_PATH), help="Watch veritabanı yolu.")
def watch_run(date, db_path):
    """Kayıtlı takip kurallarını güncel veya belirtilen tarihli Resmi Gazete üzerinde çalıştırır."""
    async def run_once():
        async with ResmiGazeteClient() as client:
            gazette = await client.get_gazette_by_date(date) if date else await client.get_todays_gazette()
        docs = [it.to_canonical(mukerrer=gazette.mukerrer, mukerrer_no=gazette.mukerrer_no) for it in gazette.items]
        with WatchStore(db_path) as store:
            return await evaluate_and_notify(store, docs)

    report = asyncio.run(run_once())
    click.echo(json.dumps(report.model_dump(), ensure_ascii=False, indent=2))


@watch.command("history")
@click.option("--limit", default=50, type=int, help="Listelenecek maksimum geçmiş kaydı.")
@click.option("--db", "db_path", default=str(DEFAULT_WATCH_DB_PATH), help="Watch veritabanı yolu.")
def watch_history(limit, db_path):
    """Bildirim gönderim geçmişini listeler."""
    with WatchStore(db_path) as store:
        history = store.list_history(limit=limit)
    click.echo(json.dumps(history, ensure_ascii=False, indent=2))


@watch.command("feed")
@click.option("-d", "--date", default=None, help="Besleme üretilecek tarih (varsayılan: bugün).")
@click.option(
    "-f", "--format", "feed_format",
    type=click.Choice(["rss", "atom"], case_sensitive=False),
    default="rss",
    help="Besleme formatı ('rss' veya 'atom').",
)
@click.option("-o", "--output", "output_path", default=None, help="Çıktı dosya yolu (boşsa stdout).")
def watch_feed(date, feed_format, output_path):
    """Günün veya belirtilen tarihteki Resmi Gazete için RSS 2.0 veya Atom 1.0 XML üretir."""
    async def fetch_docs():
        async with ResmiGazeteClient() as client:
            gazette = await client.get_gazette_by_date(date) if date else await client.get_todays_gazette()
        return [it.to_canonical(mukerrer=gazette.mukerrer, mukerrer_no=gazette.mukerrer_no) for it in gazette.items]

    docs = asyncio.run(fetch_docs())
    xml_text = generate_atom_feed(docs) if feed_format.lower() == "atom" else generate_rss_feed(docs)
    if output_path:
        with open(output_path, "w", encoding="utf-8") as handle:
            handle.write(xml_text)
        click.echo(json.dumps({"written": output_path, "items": len(docs), "format": feed_format.lower()}))
    else:
        click.echo(xml_text)


@cli.command("today")
@click.option("-c", "--category", default=None, help="Belirli bir bölüme veya kategoriye göre filtrele.")
@click.option("-j", "--json-output", is_flag=True, default=False, help="Sonuçları JSON formatında yazdırır.")
@click.pass_context
def today(ctx, category, json_output):
    """Günün Resmi Gazete sayısını listeler (`daily` kısayolu)."""
    ctx.invoke(daily, date=None, mukerrer=None, category=category, json_output=json_output)


@cli.command("issues")
@click.option("-d", "--date", required=True, help="Tarih (GG.AA.YYYY veya YYYY-MM-DD).")
@click.option("--max-mukerrer", default=5, type=int, help="Kontrol edilecek maksimum mükerrer sayısı.")
@click.option("-j", "--json-output", is_flag=True, default=False, help="Sonuçları JSON formatında yazdırır.")
@click.pass_context
def issues(ctx, date, max_mukerrer, json_output):
    """Belirli bir tarihteki normal ve tüm mükerrer Resmi Gazete sayılarını keşfeder."""
    async def run_discover():
        async with ResmiGazeteClient() as client:
            return await client.discover_issues(date, max_mukerrer=max_mukerrer)

    found = asyncio.run(run_discover())
    if found and found[0].error:
        err_msg = found[0].error
        if json_output:
            click.echo(json.dumps({"error": err_msg, "status": found[0].status.value}, ensure_ascii=False, indent=2))
        else:
            err_console.print(f"[bold red]Hata:[/bold red] {escape(err_msg)}")
        ctx.exit(1)

    summary = [
        {
            "tarih": g.tarih,
            "sayi": g.sayi,
            "mukerrer": g.mukerrer,
            "mukerrer_no": g.mukerrer_no,
            "item_count": len(g.items),
        }
        for g in found
        if not g.error
    ]
    # Sondaki hata kaydı, mükerrer listesinin eksik olabileceğini gösterir.
    failure = found[-1].error if found else None
    exit_code = 1 if failure else 0
    if failure:
        err_console.print(f"[bold red]Hata:[/bold red] Mükerrer sayılar denetlenemedi: {escape(failure)}")

    if json_output:
        click.echo(json.dumps(summary, ensure_ascii=False, indent=2))
        ctx.exit(exit_code)

    if not summary:
        console.print("[yellow]Belirtilen tarihte yayımlanmış sayı bulunamadı.[/yellow]")
        return

    for idx, entry in enumerate(summary, 1):
        label = f" ({entry['mukerrer_no']})" if entry["mukerrer"] else ""
        console.print(
            f"{idx}. [bold]{escape(str(entry['tarih'] or date))}[/bold] — "
            f"Sayı {escape(str(entry['sayi'] or '-'))}{escape(label)} "
            f"([cyan]{entry['item_count']} madde[/cyan])"
        )
    ctx.exit(exit_code)


@cli.command("read")
@click.argument("url")
@click.option("-j", "--json-output", is_flag=True, default=False, help="Sonucu JSON formatında yazdırır.")
@click.pass_context
def read_doc(ctx, url, json_output):
    """Verilen Resmi Gazete belge URL'sinin (HTML/PDF) metnini okur."""
    async def run_read():
        async with ResmiGazeteClient() as client:
            return await client.get_document_content(url)

    doc = asyncio.run(run_read())
    if doc.error:
        if json_output:
            click.echo(json.dumps({"error": doc.error, "status": doc.status.value}, ensure_ascii=False, indent=2))
        else:
            err_console.print(f"[bold red]Doküman Hatası:[/bold red] {escape(doc.error)}")
        ctx.exit(1)

    if json_output:
        click.echo(json.dumps(doc.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return

    click.echo(doc.icerik)


@cli.command("download")
@click.argument("url")
@click.option("-o", "--output-dir", default=".", help="Belgenin indirileceği dizin.")
@click.option("--filename", default=None, help="Opsiyonel hedef dosya adı.")
@click.pass_context
def download_doc(ctx, url, output_dir, filename):
    """Orijinal Resmi Gazete belgesini (HTML/PDF) güvenli şekilde yerel diske indirir."""
    async def run_download():
        async with ResmiGazeteClient() as client:
            return await client.download_document(url, output_dir, filename=filename)

    result = asyncio.run(run_download())
    if result.error:
        err_console.print(f"[bold red]İndirme Hatası:[/bold red] {escape(result.error)}")
        ctx.exit(1)
    click.echo(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))


@cli.command("doctor")
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Kontrol edilecek yerel arşiv veritabanı yolu.")
@click.option("-j", "--json-output", is_flag=True, default=False, help="Tanı raporunu JSON olarak yazdırır.")
def doctor(db_path, json_output):
    """Ortam, opsiyonel bağımlılıklar ve yerel arşiv sağlığını kontrol eder."""
    extras = {
        "mcp": importlib.util.find_spec("mcp") is not None,
        "pdf": importlib.util.find_spec("pypdf") is not None,
        "tui": importlib.util.find_spec("textual") is not None,
        "parquet": importlib.util.find_spec("pyarrow") is not None,
    }
    with ArchiveStore(db_path) as store:
        archive_status = store.get_status()
        archive_verify = store.verify()

    report = {
        "version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "optional_extras": extras,
        "archive": archive_status,
        "archive_integrity": archive_verify,
    }
    if json_output:
        click.echo(json.dumps(report, ensure_ascii=False, indent=2))
        return

    console.print(f"[bold cyan]resmi-gazete-cli {__version__}[/bold cyan] — Python {report['python']}")
    for name, installed in extras.items():
        mark = "[green]✓[/green]" if installed else "[dim]—[/dim]"
        console.print(f"  {mark} {escape(f'extra[{name}]')}")
    console.print(
        f"  Arşiv: {archive_status['documents_count']} belge, "
        f"bütünlük={'OK' if archive_verify['ok'] else 'HATA'}"
    )


@cli.command("completion")
@click.argument("shell", type=click.Choice(["bash", "zsh", "fish"], case_sensitive=False))
def completion(shell):
    """Bash, Zsh veya Fish için kabuk otomatik tamamlama (shell completion) komutunu üretir."""
    shell_lower = shell.lower()
    if shell_lower == "bash":
        click.echo('eval "$(_RGAZETE_COMPLETE=bash_source rgazete)"')
    elif shell_lower == "zsh":
        click.echo('eval "$(_RGAZETE_COMPLETE=zsh_source rgazete)"')
    else:
        click.echo("_RGAZETE_COMPLETE=fish_source rgazete | source")


@cli.command("tui")
@click.option("--db", "db_path", default=str(DEFAULT_ARCHIVE_PATH), help="Yerel arşiv veritabanı yolu.")
@click.pass_context
def tui_cmd(ctx, db_path):
    """İnteraktif Textual terminal arayüzünü (TUI) başlatır."""
    from resmi_gazete_cli.tui import run_tui

    try:
        run_tui(db_path=db_path)
    except ImportError as exc:
        err_console.print(f"[bold red]Eksik Bağımlılık:[/bold red] {escape(str(exc))}")
        ctx.exit(1)


__all__ = [
    "cli",
    "daily",
    "today",
    "issues",
    "read_doc",
    "download_doc",
    "doctor",
    "completion",
    "tui_cmd",
    "search",
    "archive",
    "watch",
    "tr_lower",
    "MEVZUAT_ALIASES",
    "MUKERRER_ALIASES",
    "render_search_markdown",
    "render_search_table",
]

if __name__ == "__main__":
    cli()
