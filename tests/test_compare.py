"""Compare online: product picked from the bill, search links, and the price maths."""

from decimal import Decimal

from pactcheck.compare import compare, parse_price, purchase, search_links, search_words
from pactcheck.schemas import CaseFacts, ObservedCharge


def _charge(i, desc, amount, item="product", **kw):
    return ObservedCharge(item_id=f"c{i}", item=item, description=desc, amount=Decimal(amount), **kw)


def test_single_product_uses_bill_total():
    facts = CaseFacts(charges=[_charge(1, "Sofa Set 3+2 Seater Teak Wood (HSN 9401)", "40000", tax_mode="exclusive",
                                       tax_rate=Decimal(18))], bill_total=Decimal("47200"))
    p = purchase(facts)
    assert p.paid_each == Decimal("47200.00")
    assert p.query == "Sofa Set 3+2 Seater Teak Wood"


def test_main_item_adds_gst_and_skips_fees():
    facts = CaseFacts(charges=[
        _charge(1, "Smart TV 55 inch 4K", "40000", tax_mode="exclusive", tax_rate=Decimal(18)),
        _charge(2, "Installation", "999", item="installation"),
        _charge(3, "Wall bracket", "1500"),
    ], bill_total=Decimal("49999"))
    p = purchase(facts)
    assert p.name == "Smart TV 55 inch 4K" and p.paid_each == Decimal("47200.00")


def test_quantity_gives_price_each():
    facts = CaseFacts(charges=[_charge(1, "Dining chair oak", "12000", quantity=Decimal(4), tax_mode="inclusive"),
                               _charge(2, "Delivery", "500", item="delivery")])
    assert purchase(facts).paid_each == Decimal("3000.00")


def test_plans_and_empty_bills_have_nothing_to_compare():
    assert purchase(CaseFacts()) is None
    assert purchase(CaseFacts(charges=[_charge(1, "Fibre 100 Mbps plan", "599", item="plan")])) is None


def test_search_words_drop_codes():
    assert search_words("Supply of Sofa Set 852872 SKU: AB12 L-shape") == "Sofa Set L-shape"


def test_links_are_encoded():
    links = dict(search_links('Sofa 3+2 "teak"'))
    assert links["Amazon"] == "https://www.amazon.in/s?k=Sofa+3%2B2+%22teak%22"
    assert set(links) == {"Amazon", "Flipkart", "Google Shopping"}


def test_parse_price():
    assert parse_price("₹1,20,000") == Decimal("120000")
    assert parse_price("Rs. 42,999/-") == Decimal("42999")
    assert parse_price("abc") is None and parse_price("0") is None and parse_price("") is None


def test_cheaper_online_names_the_site():
    r = compare(Decimal("47200"), Decimal("43000"), "Amazon")
    assert r.kind == "cheaper_online" and r.difference == Decimal("4200.00") and r.percent == Decimal("8.9")
    assert "Amazon" in r.headline and "₹4,200" in r.headline


def test_good_price_when_paid_less():
    r = compare(Decimal("47200"), Decimal("50200"))
    assert r.kind == "good_price" and r.difference == Decimal("3000.00") and "₹3,000" in r.headline


def test_within_one_rupee_is_same():
    assert compare(Decimal("100"), Decimal("100.80")).kind == "same"


def test_search_words_drop_amounts_and_gst_but_keep_sizes():
    assert search_words("Ex-Showroom Price Base 12 91 724.14 + 28 GST +") == "Ex-Showroom Price Base"
    assert search_words("Smart TV 55 inch 4K") == "Smart TV 55 inch 4K"
    assert search_words("Sofa 3 seater teak") == "Sofa 3 seater teak"


# Search words must be short, clean and still name the product, for any kind of product and for OCR text.
import pytest  # noqa: E402


@pytest.mark.parametrize("billed,expected", [
    ('Samsung 55" 4K UHD 852872 R Smart TV (UA 55C)', "Samsung 55 inch 4K UHD Smart TV UA55C"),  # local OCR of a photo
    ('Samsung 55" 4K UHD Smart TV (UA55C)', "Samsung 55 inch 4K UHD Smart TV UA55C"),  # Textract
    ("LG 1.5 Ton 5 Star Inverter Split AC (RS-Q19YNZE)", "LG 1.5 Ton 5 Star Inverter Split AC RS-Q19YNZE"),
    ("Apple iPhone 15 128GB Black", "Apple iPhone 15 128GB Black"),
    ("Whirlpool 265 L 3 Star Frost Free Double Door Refrigerator", "Whirlpool 265L 3 Star Frost Free Double Door Refrigerator"),
    ("Sofa Set 3+2 Seater Teak Wood 40,000.00", "Sofa Set 3+2 Seater Teak Wood"),
    ("Single band router Rs 2,999", "Single band router"),
    ("22k Gold Necklace (25g)", "22k Gold Necklace 25g"),
    ("Dining chair oak qty 4", "Dining chair oak"),
    ("Heavy Duty Wall Mount 732690 R Bracket", "Heavy Duty Wall Mount Bracket"),
])
def test_search_words_for_many_products(billed, expected):
    assert search_words(billed) == expected


def test_search_words_never_too_long_or_empty_of_letters():
    words = search_words("Godrej Interio Slimline 4 Door Steel Wardrobe with Locker and Mirror Grey Matte Finish 2100mm")
    assert 0 < len(words.split()) <= 10


def test_google_uses_current_shopping_address():
    assert dict(search_links("tv"))["Google Shopping"].startswith("https://www.google.com/search?udm=28&q=")
