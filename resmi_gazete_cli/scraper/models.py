from enum import Enum
from typing import Optional, List, Union
from pydantic import BaseModel, Field


class FetchStatus(str, Enum):
    """Veri çekme ve ayrıştırma işleminin yapısal durum kodu."""

    SUCCESS = "SUCCESS"
    NOT_PUBLISHED = "NOT_PUBLISHED"
    NOT_FOUND = "NOT_FOUND"
    PARTIAL = "PARTIAL"
    SCHEMA_CHANGED = "SCHEMA_CHANGED"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    SECURITY_BLOCKED = "SECURITY_BLOCKED"
    INVALID_INPUT = "INVALID_INPUT"
    ERROR = "ERROR"


class DocumentProvenance(BaseModel):
    """Belgenin kaynak izlenebilirliği (provenance) ve bütünlük meta verileri."""

    source_url: str = Field(..., description="Belgenin indirildiği son doğrulanmış kaynak URL")
    fetched_at: str = Field(..., description="Belgenin alındığı UTC ISO-8601 zaman damgası")
    sha256: str = Field(..., description="Ham belgenin SHA-256 özeti")
    content_length: int = Field(0, ge=0, description="Ham belgenin bayt cinsinden boyutu")
    encoding: Optional[str] = Field(None, description="Tespit edilen karakter kodlaması (HTML için)")
    content_type: str = Field("text/html", description="Belgenin MIME türü")


class DocumentPage(BaseModel):
    """PDF veya çok sayfalı belgenin tekil sayfa metni."""

    page_number: int = Field(..., ge=1, description="1-tabanlı sayfa numarası")
    text: str = Field("", description="Sayfadan çıkarılan metin")


class CanonicalDocument(BaseModel):
    """Günlük gazete (daily) ve arama (search) sonuçlarını birleştiren ortak belge modeli."""

    document_id: str = Field(..., description="Kararlı tekil belge kimliği (örn. rg:<16-hex>)")
    baslik: str = Field(..., description="Belge başlığı veya konusu")
    tarih: Optional[str] = Field(None, description="Resmi Gazete yayım tarihi")
    sayi: Optional[str] = Field(None, description="Resmi Gazete sayısı")
    mukerrer: bool = Field(False, description="Mükerrer sayı olup olmadığı")
    mukerrer_no: Optional[str] = Field(None, description="Mükerrer sayısı")
    bolum: Optional[str] = Field(None, description="Ana bölüm")
    alt_kategori: Optional[str] = Field(None, description="Alt kategori")
    kategori: Optional[str] = Field(None, description="Tam kategori hiyerarşisi")
    mevzuat_adi: Optional[str] = Field(None, description="Mevzuat türü adı")
    kanun_karar_no: Optional[str] = Field(None, description="Kanun veya karar numarası")
    url: Optional[str] = Field(None, description="Kanonik belge URL'i")
    source: str = Field("daily", description="Kayıt kaynağı ('daily', 'search' veya 'document')")


class GazetteItem(BaseModel):
    """Resmi Gazete'de yayımlanan tekil bir karar, kanun veya ilan maddesi."""

    tarih: Optional[str] = Field(None, description="Resmi Gazete yayım tarihi (örn. 18.11.2026)")
    sayi: Optional[str] = Field(None, description="Resmi Gazete sayısı (örn. 33434)")
    bolum: Optional[str] = Field(None, description="Ana Bölüm (örn. Yürütme ve İdare Bölümü, İlan Bölümü)")
    alt_kategori: Optional[str] = Field(None, description="Alt Kategori (örn. Cumhurbaşkanı Kararları, Yönetmelik)")
    kategori: Optional[str] = Field(None, description="Tam Kategori hiyerarşisi")
    baslik: str = Field(..., description="Karar, ilan veya mevzuat başlığı")
    link: Optional[str] = Field(None, description="Karara veya ilana ait tam bağlantı linki")

    def to_canonical(self, *, mukerrer: bool = False, mukerrer_no: Optional[str] = None) -> CanonicalDocument:
        """GazetteItem kaydını kararlı kimlikli CanonicalDocument modeline dönüştürür."""
        from .documents import canonicalize_url, compute_document_id

        doc_id = compute_document_id(
            url=self.link,
            tarih=self.tarih,
            sayi=self.sayi,
            baslik=self.baslik,
        )
        return CanonicalDocument(
            document_id=doc_id,
            baslik=self.baslik,
            tarih=self.tarih,
            sayi=self.sayi,
            mukerrer=mukerrer,
            mukerrer_no=mukerrer_no,
            bolum=self.bolum,
            alt_kategori=self.alt_kategori,
            kategori=self.kategori,
            url=canonicalize_url(self.link) if self.link else None,
            source="daily",
        )


class DailyGazette(BaseModel):
    """Günün Resmi Gazete sayısı ve içerik listesi."""

    tarih: Optional[str] = Field(None, description="Gazete tarihi")
    sayi: Optional[str] = Field(None, description="Gazete sayısı")
    mukerrer: bool = Field(False, description="Mükerrer sayı olup olmadığı")
    mukerrer_no: Optional[str] = Field(None, description="Mükerrer sayısı (örn. 1. Mükerrer)")
    items: List[GazetteItem] = Field(default_factory=list, description="Yayımlanan maddeler")
    status: FetchStatus = Field(FetchStatus.SUCCESS, description="İşlem durum kodu")
    error: Optional[str] = Field(None, description="Oluşan hata mesajı (varsa)")


class SearchCriteria(BaseModel):
    """Resmi Gazete /Home/Filter arama kriterleri."""

    kelime: Optional[str] = Field("", max_length=250, description="Genel aranacak kelime veya kelime öbeği")
    baslangic_tarihi: Optional[str] = Field("", max_length=30, description="Başlangıç Tarihi (GG.AA.YYYY veya YYYY-MM-DD)")
    bitis_tarihi: Optional[str] = Field("", max_length=30, description="Bitiş Tarihi (GG.AA.YYYY veya YYYY-MM-DD)")
    sayi: Optional[str] = Field("", max_length=50, description="Resmi Gazete sayısı")
    mevzuat_sayisi: Optional[str] = Field("", max_length=50, description="Kanun/Karar/Mevzuat sayısı")
    mukerrer: Optional[str] = Field("", max_length=50, description="Mükerrer durumu ('', 'HAYIR', 'EVET', 'EVET2' vb.)")
    mevzuat_turu: Optional[str] = Field(
        "", max_length=50, description="Mevzuat türü kodu (örn. '0010' KANUNLAR, '0500' TEBLİĞLER)"
    )
    kurum_kodu: Optional[str] = Field("", max_length=50, description="Kurum kodu")
    page: int = Field(1, ge=1, le=10000, description="Sayfa numarası (1-indexed)")
    page_size: int = Field(10, ge=1, le=100, description="Sayfa başı kayıt sayısı")


class SearchResultItem(BaseModel):
    """Resmi Gazete arama sonucu tekil maddesi."""

    konu: str = Field(..., description="Karar veya mevzuat konusu/başlığı")
    mevzuat_adi: Optional[str] = Field(None, description="Mevzuat kategorisi/adı (örn. KANUNLAR, TEBLİĞLER)")
    resmi_gazete_sayisi: Optional[Union[int, str]] = Field(None, description="Resmi Gazete sayısı")
    kanun_karar_no: Optional[str] = Field(None, description="Kanun veya Karar numarası")
    tarih: Optional[str] = Field(None, description="Resmi Gazete yayım tarihi (GG.AA.YYYY)")
    mukerrer: Optional[str] = Field(None, description="Mükerrer durumu (HAYIR, EVET vb.)")
    mukerrer_sayisi: Optional[Union[int, str]] = Field(None, description="Mükerrer sayısı (varsa)")
    url: Optional[str] = Field(None, description="Bağlantı URL'i")

    def to_canonical(self) -> CanonicalDocument:
        """SearchResultItem kaydını kararlı kimlikli CanonicalDocument modeline dönüştürür."""
        from .documents import canonicalize_url, compute_document_id

        sayi_str = str(self.resmi_gazete_sayisi) if self.resmi_gazete_sayisi is not None else None
        is_mukerrer = bool(self.mukerrer and self.mukerrer.upper().startswith("EVET"))
        mukerrer_no = str(self.mukerrer_sayisi) if self.mukerrer_sayisi is not None else None
        doc_id = compute_document_id(
            url=self.url,
            tarih=self.tarih,
            sayi=sayi_str,
            baslik=self.konu,
        )
        return CanonicalDocument(
            document_id=doc_id,
            baslik=self.konu,
            tarih=self.tarih,
            sayi=sayi_str,
            mukerrer=is_mukerrer,
            mukerrer_no=mukerrer_no,
            mevzuat_adi=self.mevzuat_adi,
            kanun_karar_no=self.kanun_karar_no,
            url=canonicalize_url(self.url) if self.url else None,
            source="search",
        )


class SearchResponse(BaseModel):
    """Resmi Gazete arama sorgusu yanıt modeli."""

    total_count: int = Field(0, description="Toplam eşleşen kayıt sayısı")
    page: int = Field(1, description="Mevcut sayfa numarası")
    page_size: int = Field(10, description="Sayfa başı kayıt sayısı")
    results: List[SearchResultItem] = Field(default_factory=list, description="Arama sonuçları")
    status: FetchStatus = Field(FetchStatus.SUCCESS, description="İşlem durum kodu")
    error: Optional[str] = Field(None, description="Hata mesajı (varsa)")


class GazetteDocument(BaseModel):
    """Resmi Gazete karar veya yönetmelik doküman metin içeriği."""

    url: str = Field(..., description="Dokümanın bağlantı adresi")
    content_type: str = Field("text/html", description="MIME türü")
    icerik: str = Field("", description="Ayrıştırılmış metin içeriği")
    pages: List[DocumentPage] = Field(default_factory=list, description="Sayfa bazlı metin (PDF için)")
    provenance: Optional[DocumentProvenance] = Field(None, description="Kaynak izlenebilirlik ve SHA-256 bilgisi")
    status: FetchStatus = Field(FetchStatus.SUCCESS, description="İşlem durum kodu")
    error: Optional[str] = Field(None, description="Hata mesajı (varsa)")


class DocumentDownloadResult(BaseModel):
    """Yerel diske indirilen Resmi Gazete belgesinin sonucu."""

    url: str = Field(..., description="İndirilen belgenin kaynak URL'i")
    saved_path: Optional[str] = Field(None, description="Kaydedilen yerel dosya yolu")
    provenance: Optional[DocumentProvenance] = Field(None, description="Kaynak ve SHA-256 özeti")
    status: FetchStatus = Field(FetchStatus.SUCCESS, description="İşlem durum kodu")
    error: Optional[str] = Field(None, description="Hata mesajı (varsa)")
