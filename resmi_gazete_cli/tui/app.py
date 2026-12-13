import os
from typing import Union

from resmi_gazete_cli.storage import ArchiveStore, DEFAULT_ARCHIVE_PATH


def create_tui_app(db_path: Union[str, os.PathLike] = DEFAULT_ARCHIVE_PATH):
    """Opsiyonel 'textual' kütüphanesi ile interaktif Resmi Gazete TUI uygulamasını oluşturur."""
    try:
        from textual.app import App, ComposeResult
        from textual.containers import Horizontal
        from textual.widgets import Footer, Header, Input, Label, ListItem, ListView, Static
    except ImportError as exc:
        raise ImportError(
            "Terminal arayüzünü (TUI) başlatmak için opsiyonel 'textual' paketi gereklidir. "
            "Kurulum: pip install 'resmi-gazete-cli[tui]'"
        ) from exc

    class ResmiGazeteTUI(App):
        TITLE = "Resmî Gazete TUI"
        BINDINGS = [("q", "quit", "Çıkış")]

        def __init__(self) -> None:
            super().__init__()
            self._db_path = db_path
            self._docs = []

        def compose(self) -> ComposeResult:
            yield Header()
            yield Input(placeholder="Yerel arşivde ara (örn. bankacılık, vergi)...", id="search-input")
            with Horizontal():
                yield ListView(id="doc-list")
                yield Static("Bir belge seçin veya arama yapın.", id="doc-preview")
            yield Footer()

        def on_mount(self) -> None:
            self._refresh_results("")

        def _refresh_results(self, query: str) -> None:
            list_view = self.query_one("#doc-list", ListView)
            list_view.clear()
            with ArchiveStore(self._db_path) as store:
                resp = store.search_fts(query, page=1, page_size=50)
            self._docs = resp.results
            for idx, item in enumerate(self._docs, 1):
                list_view.append(ListItem(Label(f"{idx:02d}. {item.konu[:90]}")))

        def on_input_changed(self, event: Input.Changed) -> None:
            self._refresh_results(event.value)

        def on_list_view_selected(self, event: ListView.Selected) -> None:
            idx = event.list_view.index
            preview = self.query_one("#doc-preview", Static)
            if idx is not None and 0 <= idx < len(self._docs):
                doc = self._docs[idx]
                preview.update(
                    f"[bold]{doc.konu}[/bold]\n\n"
                    f"Tarih: {doc.tarih or '-'} | Sayı: {doc.resmi_gazete_sayisi or '-'}\n"
                    f"Tür: {doc.mevzuat_adi or '-'}\n"
                    f"Bağlantı: {doc.url or '-'}"
                )

    return ResmiGazeteTUI()


def run_tui(db_path: Union[str, os.PathLike] = DEFAULT_ARCHIVE_PATH) -> None:
    """Textual TUI uygulamasını çalıştırır."""
    app = create_tui_app(db_path=db_path)
    app.run()
