import asyncio
import inspect
import pathlib
import re
from unittest.mock import AsyncMock, patch

from resmi_gazete_cli.scraper.models import DailyGazette, GazetteItem

README_PATH = pathlib.Path(__file__).resolve().parent.parent / "README.md"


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
