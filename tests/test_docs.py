import asyncio
import html
import importlib.util
import inspect
import pathlib
import re
import shlex
from unittest.mock import AsyncMock, patch
from urllib.parse import unquote

import click
import pytest

from resmi_gazete_cli.cli.main import cli
from resmi_gazete_cli.scraper.models import DailyGazette, GazetteItem

ROOT = pathlib.Path(__file__).resolve().parent.parent
README_PATH = ROOT / "README.md"
DOCS_DIR = ROOT / "docs"


def _extract_python_blocks(markdown_text: str):
    return re.findall(r"```python\n(.*?)```", markdown_text, flags=re.DOTALL)


def test_readme_python_examples_compile_and_run():
    """README.md içindeki Python SDK örneklerinin derlenebilir ve çalıştırılabilir olduğunu doğrular."""
    text = README_PATH.read_text(encoding="utf-8")
    blocks = _extract_python_blocks(text)
    assert len(blocks) >= 1

    mock_gazette = DailyGazette(
        tarih="18 Kasım 2026",
        sayi="33434",
        items=[
            GazetteItem(
                bolum="YÜRÜTME VE İDARE BÖLÜMÜ",
                kategori="YÜRÜTME VE İDARE BÖLÜMÜ / YÖNETMELİK",
                baslik="Örnek Yönetmelik",
                link="https://resmigazete.gov.tr/ornek.htm",
            )
        ],
    )

    for block in blocks:
        compile(block, "README.md", "exec")
        namespace = {"__name__": "readme_test"}
        exec(block, namespace)
        if "main" in namespace and inspect.iscoroutinefunction(namespace["main"]):
            with patch(
                "resmi_gazete_cli.scraper.client.ResmiGazeteClient.get_todays_gazette",
                new_callable=AsyncMock,
                return_value=mock_gazette,
            ):
                asyncio.run(namespace["main"]())


def _shell_commands():
    """Dokümantasyon ve sitedeki rgazete komutlarını (kaynak, argümanlar) olarak toplar."""
    texts = {path.name: path.read_text(encoding="utf-8") for path in [README_PATH, *sorted(DOCS_DIR.glob("*.md"))]}
    blocks = [(name, block) for name, text in texts.items() for block in re.findall(r"```bash\n(.*?)```", text, re.S)]
    site = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    snippets = re.findall(r"<pre><code[^>]*>(.*?)</code>", site, re.S)
    blocks += [("site/index.html", html.unescape(snippet)) for snippet in snippets]
    commands = []
    for name, block in blocks:
        for line in block.splitlines():
            args = shlex.split(re.split(r" (?:\||>>?) ", line)[0], comments=True)
            if args and args[0] in ("rgazete", "resmi-gazete-cli"):
                commands.append((name, args[1:]))
    return commands


def test_documented_commands_parse():
    """Belgelenen her komutun gerçek CLI seçenekleriyle ayrıştırıldığını, çalıştırmadan doğrular."""
    commands = _shell_commands()
    assert len(commands) > 30
    for source, args in commands:
        if args == ["--version"]:
            continue
        command, name = cli, "rgazete"
        while isinstance(command, click.Group):
            assert args and args[0] in command.commands, f"{source}: bilinmeyen komut: {name} {args}"
            name, *args = args
            command = command.commands[name]
        try:
            command.make_context(name, list(args))
        except click.ClickException as exc:
            raise AssertionError(f"{source}: rgazete {name} {args}: {exc.format_message()}") from exc


def test_docs_python_examples_import():
    """docs/ altındaki Python örneklerinin derlendiğini ve içe aktarımlarının çözüldüğünü doğrular."""
    for path in sorted(DOCS_DIR.glob("*.md")):
        for block in _extract_python_blocks(path.read_text(encoding="utf-8")):
            exec(compile(block, path.name, "exec"), {"__name__": "docs_test"})


def _load_site_builder():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_site_builds_with_valid_internal_links(tmp_path):
    """Sitenin derlendiğini, her docs sayfasının yayımlandığını ve yerel bağlantıların çözüldüğünü doğrular."""
    builder = _load_site_builder()
    output = tmp_path / "site"
    builder.build(output)

    assert {name for name, _ in builder.PAGES} == {path.stem for path in DOCS_DIR.glob("*.md")}
    pages = {path.resolve(): path.read_text(encoding="utf-8") for path in output.rglob("*.html")}
    for path, text in pages.items():
        for target in re.findall(r'(?:href|src)="([^"]+)"', text):
            if re.match(r"[a-z]+:", target):
                continue
            file_part, _, fragment = html.unescape(target).partition("#")
            linked = (path.parent / file_part).resolve() if file_part else path
            assert linked.is_file(), f"{path.name}: {target}"
            if fragment:
                assert f'id="{unquote(fragment)}"' in pages[linked], f"{path.name}: {target}"


def test_site_builder_rejects_broken_link():
    """Olmayan sayfa veya başlığa giden bağlantının derlemeyi durdurduğunu doğrular."""
    builder = _load_site_builder()
    for href in ("yok.md", "cli.md#yok", "#yok", "../YOK.md"):
        with pytest.raises(builder.BrokenLinkError):
            builder.rewrite_link(href, "cli", {"cli": {"search"}})


def test_readme_site_links_resolve(tmp_path):
    """README'deki site bağlantılarının üretilen sayfa ve başlıklara karşılık geldiğini doğrular."""
    output = tmp_path / "site"
    _load_site_builder().build(output)
    base = "https://atacanymc.github.io/resmi-gazete-cli/"
    links = re.findall(re.escape(base) + r'([^)"\s]*)', README_PATH.read_text(encoding="utf-8"))
    assert links
    for link in links:
        file_part, _, fragment = link.partition("#")
        page = output / file_part
        page = page / "index.html" if page.is_dir() else page
        assert page.is_file(), link
        if fragment:
            assert f'id="{fragment}"' in page.read_text(encoding="utf-8"), link
