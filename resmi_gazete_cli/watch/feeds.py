import xml.etree.ElementTree as ET
from typing import Sequence

from resmi_gazete_cli.scraper.documents import utc_now_iso
from resmi_gazete_cli.scraper.models import CanonicalDocument


def generate_rss_feed(
    documents: Sequence[CanonicalDocument],
    *,
    title: str = "T.C. Resmî Gazete Takip Beslemesi",
    link: str = "https://resmigazete.gov.tr",
    description: str = "Resmî Gazete karar, kanun, yönetmelik ve ilan akışı",
) -> str:
    """Verilen belgelerden geçerli RSS 2.0 XML beslemesi üretir."""
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = title
    ET.SubElement(channel, "link").text = link
    ET.SubElement(channel, "description").text = description
    ET.SubElement(channel, "lastBuildDate").text = utc_now_iso()

    for doc in documents:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = doc.baslik
        if doc.url:
            ET.SubElement(item, "link").text = doc.url
        guid = ET.SubElement(item, "guid", isPermaLink="false")
        guid.text = doc.document_id
        desc_parts = [p for p in [doc.kategori, doc.mevzuat_adi, doc.tarih, doc.sayi] if p]
        ET.SubElement(item, "description").text = " | ".join(desc_parts) if desc_parts else doc.baslik

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="unicode")


def generate_atom_feed(
    documents: Sequence[CanonicalDocument],
    *,
    title: str = "T.C. Resmî Gazete Takip Beslemesi",
    feed_id: str = "urn:resmi-gazete-cli:feed",
    link: str = "https://resmigazete.gov.tr",
) -> str:
    """Verilen belgelerden geçerli Atom 1.0 XML beslemesi üretir."""
    ns = "http://www.w3.org/2005/Atom"
    feed = ET.Element("feed", xmlns=ns)
    ET.SubElement(feed, "title").text = title
    ET.SubElement(feed, "id").text = feed_id
    ET.SubElement(feed, "updated").text = utc_now_iso()
    ET.SubElement(feed, "link", href=link)

    for doc in documents:
        entry = ET.SubElement(feed, "entry")
        ET.SubElement(entry, "title").text = doc.baslik
        ET.SubElement(entry, "id").text = f"urn:resmi-gazete:{doc.document_id}"
        ET.SubElement(entry, "updated").text = utc_now_iso()
        if doc.url:
            ET.SubElement(entry, "link", href=doc.url)
        summary_parts = [p for p in [doc.kategori, doc.mevzuat_adi, doc.tarih, doc.sayi] if p]
        ET.SubElement(entry, "summary").text = " | ".join(summary_parts) if summary_parts else doc.baslik

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(feed, encoding="unicode")
