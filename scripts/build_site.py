"""site/ dizinini kopyalar, docs/*.md sayfalarını HTML'e çevirir ve GitHub Pages çıktısını üretir."""
import html
import pathlib
import re
import shutil
import sys
from typing import Dict, List, Set, Tuple
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.token import Token

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO_BLOB_URL = "https://github.com/AtaCanYmc/resmi-gazete-cli/blob/main/"
TEMPLATE_NAME = "doc-template.html"

# Kenar menüsündeki sıra ve kısa adlar
PAGES: List[Tuple[str, str]] = [
    ("index", "Genel bakış"),
    ("install", "Kurulum"),
    ("cli", "CLI komutları"),
    ("archive", "Yerel arşiv"),
    ("watch", "Mevzuat takibi"),
    ("mcp", "MCP sunucusu"),
    ("sdk", "Python SDK"),
    ("troubleshooting", "Sorun giderme"),
]


class BrokenLinkError(ValueError):
    """Dokümantasyondaki bir iç bağlantının hedefi bulunamadığında fırlatılır."""


def slugify(text: str) -> str:
    """Başlıktan GitHub ile aynı bağlantı kimliğini üretir."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def heading_text(inline: Token) -> str:
    """Başlığın biçimlendirmesiz metnini döndürür."""
    return "".join(child.content for child in inline.children or [] if child.type in ("text", "code_inline"))


def add_heading_ids(tokens: List[Token]) -> List[Tuple[str, str, str]]:
    """Başlıklara kimlik ekler ve (etiket, kimlik, metin) listesini döndürür."""
    headings = []
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            text = heading_text(tokens[index + 1])
            slug = slugify(text)
            token.attrSet("id", slug)
            headings.append((token.tag, slug, text))
    return headings


def rewrite_link(href: str, page: str, anchors: Dict[str, Set[str]]) -> str:
    """Markdown bağlantısını site adresine çevirir; hedef yoksa derlemeyi durdurur."""
    if re.match(r"[a-z]+:", href):
        return href
    path, _, fragment = href.partition("#")
    fragment = unquote(fragment)
    if path.startswith("../"):
        target = path[3:]
        if not (ROOT / target).is_file():
            raise BrokenLinkError(f"docs/{page}.md: '{href}' bulunamadı")
        return REPO_BLOB_URL + target
    name = path[:-3] if path.endswith(".md") else path or page
    if name not in anchors or (fragment and fragment not in anchors[name]):
        raise BrokenLinkError(f"docs/{page}.md: '{href}' bulunamadı")
    suffix = f"#{fragment}" if fragment else ""
    return f"{name}.html{suffix}" if path else suffix


def rewrite_tokens(tokens: List[Token], page: str, anchors: Dict[str, Set[str]]) -> None:
    """Sayfadaki bağlantıları ve görselleri site için uyarlar."""
    for token in tokens:
        for child in token.children or []:
            if child.type == "link_open":
                child.attrSet("href", rewrite_link(str(child.attrGet("href")), page, anchors))
            elif child.type == "image":
                source = str(child.attrGet("src"))
                if not (ROOT / "docs" / source).is_file():
                    raise BrokenLinkError(f"docs/{page}.md: '{source}' görseli bulunamadı")


def render_nav(current: str) -> str:
    """Kenar menüsünü üretir."""
    items = []
    for name, label in PAGES:
        state = ' aria-current="page"' if name == current else ""
        items.append(f'<li><a href="{name}.html"{state}>{html.escape(label)}</a></li>')
    return "\n".join(items)


def render_toc(headings: List[Tuple[str, str, str]]) -> str:
    """İkinci düzey başlıklardan sayfa içi menüyü üretir."""
    links = [f'<li><a href="#{slug}">{html.escape(text)}</a></li>' for tag, slug, text in headings if tag == "h2"]
    return "\n".join(links)


def build(output: pathlib.Path) -> None:
    """Siteyi verilen dizine üretir."""
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(ROOT / "site", output, ignore=shutil.ignore_patterns(TEMPLATE_NAME, ".DS_Store"))
    docs_out = output / "docs"
    shutil.copytree(ROOT / "docs" / "assets", docs_out / "assets")

    markdown = MarkdownIt("commonmark").enable("table")
    template = (ROOT / "site" / TEMPLATE_NAME).read_text(encoding="utf-8")
    parsed = {}
    for name, _ in PAGES:
        tokens = markdown.parse((ROOT / "docs" / f"{name}.md").read_text(encoding="utf-8"))
        parsed[name] = (tokens, add_heading_ids(tokens))
    anchors = {name: {slug for _, slug, _ in headings} for name, (_, headings) in parsed.items()}

    for name, (tokens, headings) in parsed.items():
        rewrite_tokens(tokens, name, anchors)
        body = markdown.renderer.render(tokens, markdown.options, {})
        body = body.replace("<table>", '<div class="table-scroll" tabindex="0"><table>')
        body = body.replace("</table>", "</table></div>")
        values = {
            "title": html.escape(headings[0][2]),
            "page": name,
            "nav": render_nav(name),
            "toc": render_toc(headings),
            "body": body,
        }
        page = re.sub(r"\{\{(\w+)\}\}", lambda match: values[match.group(1)], template)
        (docs_out / f"{name}.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    target = ROOT / "_site"
    try:
        build(target)
    except BrokenLinkError as exc:
        sys.exit(f"Kırık bağlantı: {exc}")
    print(f"Site üretildi: {target}")
