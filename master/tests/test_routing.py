"""The right builder, the right look and the right list: a word that only names the business changes nothing."""

import pytest

import assistant_cad_cnc as cad
import change_words
import device_app
import flowchart_studio
import panel_builder
import panel_colours
import panel_pages
import panel_plan
import panel_templates
import service_builder
import service_run

pytestmark = pytest.mark.integration

_COLORS = ("#f8fafc", "#ffffff", "#4f46e5", "#06b6d4", "#f59e0b")


@pytest.mark.parametrize("said", [
    "rengarenk balonlar sayfası ekle", "kırmızı et ürünleri kategorisi ekle", "yeşil çay stok sayfası", "beyaz eşya mağazası listesi ekle", "mavi yakalı personel tablosu",
    "Mor Ahmet adlı müşteriyi sil", "beyaz tahta özelliği ekle", "koyu kahve ürününün fiyatını 90 yap", "sarı sayfalar rehberi ekle", "açık saatler tablosu ekle",
])
def test_a_colour_that_names_a_product_changes_nothing(said):
    assert panel_colours.new_palette(said, _COLORS) is None


@pytest.mark.parametrize("said", ["siyah tema", "gece modu olsun", "karanlık mod", "pastel renkler olsun", "daha canlı renkler", "gri tonları kullan", "altın rengi vurgular",
                                  "butonlar mavi olsun", "başlık kırmızı yap", "mavi ve beyaz olsun"])
def test_a_wish_about_the_look_is_understood(said):
    assert panel_colours.new_palette(said, _COLORS) is not None


@pytest.mark.parametrize(("said", "name"), [
    ("bir sayfa daha ekle: antrenörler", "Antrenörler"), ("antrenörler diye bir sayfa aç", "Antrenörler"), ("sayfa ekle: kampanyalar", "Kampanyalar"),
    ("yorumlar bölümü ekle", "Yorumlar"), ("yeni sekme: faturalar", "Faturalar"), ("iletişim sayfası da olsun", "İletişim"),
])
def test_the_name_of_a_new_page(said, name):
    assert panel_pages.new_page_name(said, ["Üye Listesi"]) == name


def test_a_qualified_page_is_added_beside_the_one_it_names():
    assert panel_pages.new_page_name("gecikmeyen üyeler sayfası ekle", ["Üyeler"]) == "Gecikmeyen Üyeler"
    assert panel_pages.new_page_name("üyeler sayfası ekle", ["Üyeler"]) == ""


@pytest.mark.parametrize("said", ["üye listesi sayfasına arama bölümü ekle", "bu sayfaya bir buton ekle", "sayfayı sil"])
def test_a_part_of_a_page_is_not_a_new_page(said):
    assert panel_pages.new_page_name(said, ["Üye Listesi"]) == ""


@pytest.mark.parametrize("said", ["menü sola kaysın", "yazılar çok küçük", "başlığı ortala", "silme onayı sorsun", "daha hızlı açılsın", "fiyatlar yanlış hesaplanıyor"])
def test_observations_about_the_app_are_change_requests(said):
    assert change_words.wants_change(said)


_RECORDS = {"uyeler": {"id": 1, "ad": "a", "bitisTarihi": "2026-01-01", "kayitTarihi": "2025-01-01", "ucret": 5, "borc": 0}, "urunler": {"id": 1, "ad": "x", "stok": 2, "fiyat": 9}}


@pytest.mark.parametrize(("said", "op", "field"), [
    ("gecikmemiş üyeler", "notpast", "bitisTarihi"), ("gecikmeyen ödemeler", "notpast", "bitisTarihi"), ("stoğu 3'ten az olmayanlar", "ge", "stok"), ("borcu olan üyeler", "gt", "borc"),
    ("bu ay kayıt olanlar", "month", "kayitTarihi"), ("stoğu biten ürünler", "le", "stok"), ("100 TL üzeri ürünler", "gt", "fiyat"), ("fiyatı 5 ile 10 arasında olanlar", "between", "fiyat"),
    ("en pahalı 5 ürün", "top", "fiyat"), ("son 7 günde gelenler", "recent", "kayitTarihi"),
])
def test_filters_keep_their_direction_and_field(said, op, field):
    _, rule = panel_templates.rule_of(said, _RECORDS)
    assert (rule["op"], rule["field"]) == (op, field)


@pytest.mark.parametrize("said", ["geciken üye sayısını gösteren grafik", "gecikme faizi hesaplama", "yaklaşmayan etkinlikler"])
def test_a_chart_or_a_calculation_is_not_a_filtered_list(said):
    assert panel_templates.rule_of(said, _RECORDS) is None


@pytest.mark.parametrize("said", ["teknik servis arıza kayıt programı istiyorum", "okul servisi takip uygulaması yap", "yemek servisi için garson uygulaması yap"])
def test_a_trade_called_service_is_not_a_backend(said):
    assert not service_builder.wants_service(said)


@pytest.mark.parametrize("said", ["python ile kullanıcıları tutan bir arka uç yap", "fastapi ile blog api'si", "backend yaz stok için"])
def test_backend_requests_are_services(said):
    assert service_builder.wants_service(said)


def test_shops_diagrams_and_questions_go_where_they_belong():
    assert not device_app.wants("mikrofon satan mağaza sitesi yap") and not device_app.wants("kamera kiralama sitesi yap")
    for said in ("iş akışı yazılımı satan site yap", "video akış sitesi yap", "nakit akışı tablosu hazırla"):
        assert not flowchart_studio.is_flow_request(said)
    for said in ("hesap makinesi istiyorum", "todo app", "portfolyo sitem olsun"):
        assert cad.is_project_build_request(said, None)
    assert not cad.is_project_build_request("oyun yapmak zor mu", None)


@pytest.mark.parametrize(("said", "name"), [("cobol ile servis yaz", "COBOL"), ("haskell ile api yaz", "Haskell"), ("swift ile servis yaz", "Swift"), ("fortran ile servis yaz", "Fortran"),
                                            ("kotlin ile servis yaz", ""), ("php ile rest api yaz", ""), ("python ile servis yaz", ""), ("dart oyunu skor tutan uygulama yap", "")])
def test_a_language_we_cannot_write_is_named(said, name):
    assert service_run.unsupported_language(said) == name


def test_the_language_asked_for_is_the_one_chosen():
    assert service_run.language_of("java script ile servis yaz") == "node"
    assert service_run.language_of("java istemiyorum python yaz") == "python"
    assert service_run.unsupported_databases("mongodb ve redis ile servis") == ["MongoDB", "Redis"]


@pytest.mark.parametrize(("said", "names"), [
    ("Ekranlar: Antrenörler - liste ve form (ad, uzmanlık), Dersler - liste, Raporlar", ["Antrenörler", "Dersler", "Raporlar"]),
    ("Ekranlar: Ana Sayfa, Ürünler (Ör. kalem, defter), Sepet", ["Ana Sayfa", "Ürünler", "Sepet"]),
    ("Sayfalar: 1) Özet 2) Üyeler 3) Ödemeler", ["Özet", "Üyeler", "Ödemeler"]),
    ("Ekranlar:\n- Özet\n- Üyeler\n- Ödemeler", ["Özet", "Üyeler", "Ödemeler"]),
    ("Üç sayfalı olsun: özet, üyeler ve ödemeler.", ["Özet", "Üyeler", "Ödemeler"]),
    ("Ekranlar: Özet ve Üyeler", ["Özet", "Üyeler"]),
    ("Pages: Home, Members, Payments", ["Home", "Members", "Payments"]),
])
def test_page_lists_are_read_however_they_are_written(said, names):
    spec = panel_builder.parse("Uygulama. " + said)
    assert spec is not None and [name for name, _ in spec.screens] == names


@pytest.mark.parametrize(("said", "seconds"), [("acelem var", 600), ("5 dakikada bitir", 300), ("yarım saat", 1800), ("30 saniyede yap", 30), ("30 dakikalık randevu sistemi", 0)])
def test_time_budgets(said, seconds):
    assert panel_plan.budget_seconds(said) == seconds


def test_a_full_stop_typed_for_a_comma_does_not_lose_the_pages():
    spec = panel_builder.parse("Uygulama. Ekranlar: Özet. Üyeler, Ödemeler, Raporlar")
    assert [name for name, _ in spec.screens] == ["Özet", "Üyeler", "Ödemeler", "Raporlar"]
    kept = panel_builder.parse("Ekranlar: Özet, Üyeler. Renkler mavi olsun, koyu tema kullan.")
    assert [name for name, _ in kept.screens] == ["Özet", "Üyeler"]
