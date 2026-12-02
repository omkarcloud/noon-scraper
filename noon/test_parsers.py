"""Offline tests for the noon parsers and their value helpers.

    python -m pytest noon/test_parsers.py -q

Fixtures are real answers of www.noon.com captured 2026-11-28 and 2026-12-02
through a UAE exit (noon/fixtures/; parsers.py's docstring dates each one).
A `.gz` fixture is the same answer packed. No network.
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from noon import parsers as P  # noqa: E402
from scraper_utils import tanstack  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load(name):
    path = os.path.join(FX, name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
    else:
        with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
            text = f.read()
    return json.loads(text) if name.endswith(".json") else text


def reviews_of(name):
    return P.reviews_page_data(tanstack.loader_data(load(name)))


@pytest.fixture(scope="module")
def search():
    return P.parse_listing(load("search_iphone.json"), "ae", "en", 1)


@pytest.fixture(scope="module")
def iphone():
    return P.parse_product(load("product_N70211544V.json"), "ae", "en")


# ---- values ---------------------------------------------------------------------------

def test_text_strips_tags_and_names_the_currency():
    assert P.text("Get it <b>Tomorrow</b>") == "Get it Tomorrow"
    assert P.text("Free shipping over <b> 199</b>") == "Free shipping over AED 199"
    assert P.text("<b>Earn  434.90</b> cashback") == "Earn SAR 434.90 cashback"
    assert P.text("") is None and P.text(None) is None and P.text(5) is None


def test_long_text_reads_html_and_keeps_plain_lines():
    assert P.long_text("<p>One</p><ul><li>a</li><li><strong>b</strong></li></ul>") == "One\n- a\n- b"
    assert P.long_text("line one\n\nline two") == "line one\n\nline two"
    assert P.long_text("  ") is None and P.long_text(None) is None


@pytest.mark.parametrize("value,expected", [
    ("12-17-2026, 17:00:00", "2026-12-17"), ("11-28-2026, 08:41:42", "2026-11-28"), ("1-2-2026", "2026-01-02"),
    ("", None), (None, None), ("13-40-2026, 00:00:00", None), ("2026-12-17", None),
])
def test_month_first_date(value, expected):
    assert P.month_first_date(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("March, 2018", "2018-03"), ("December, 2020", "2020-12"), ("march 2018", "2018-03"), ("Smarch, 2018", None),
    ("2018", None), (None, None),
])
def test_year_month(value, expected):
    assert P.year_month(value) == expected


def test_pricing_reads_the_sites_pair():
    assert P.pricing(3399, 3099, "ae") == {"price": 3099, "original_price": 3399, "discount_percent": 9, "currency": "AED"}
    assert P.pricing(20000, None, "sa") == {"price": 20000, "original_price": None, "discount_percent": None, "currency": "SAR"}
    assert P.pricing(91615.05, None, "eg")["price"] == 91615.05 and P.pricing(306.18, 286, "kw")["currency"] == "KWD"
    assert P.pricing(None, None, "ae") == {"price": None, "original_price": None, "discount_percent": None, "currency": None}
    assert P.pricing(100, 100, "ae")["original_price"] is None            # a sale price that is no discount


def test_highlights_and_rank():
    assert P.highlights("256GB <divider> | </divider> 3692mAh") == ["256GB", "3692mAh"]
    assert P.highlights("1.44L <divider> | </divider>  0.58/100ml") == ["1.44L", "AED 0.58/100ml"]
    assert P.highlights("") == [] and P.highlights(None) == []
    assert P.rank("#31") == 31 and P.rank("") is None and P.rank(None) is None


# ---- result pages ---------------------------------------------------------------------

def test_search_page(search):
    assert search["title"] == "iphone" and search["sort"] == "recommended" and search["breadcrumbs"] == []
    assert len(search["products"]) == 50 and len(search["sponsored_products"]) == 22
    assert search["pagination"] == {"page": 1, "items_per_page": 50, "total_pages": 10, "total_count": 1693}


def test_search_row(search):
    row = search["products"][0]
    assert row["sku"] == "N70211553V"
    assert row["name"].startswith("iPhone 17 256GB (Nano SIM + eSIM) Black")
    assert row["link"] == ("https://www.noon.com/uae-en/iphone-17-256gb-nano-sim-esim-black-5g-with-facetime-"
                           "international-version/N70211553V/p/?o=f3fa43083443313e")
    assert row["brand"] == "Apple" and row["brand_code"] == "apple"
    assert row["image"].startswith("https://f.nooncdn.com/p/pzsku/") and len(row["images"]) == 5
    assert (row["price"], row["original_price"], row["discount_percent"], row["currency"]) == (3099, 3399, 9, "AED")
    assert row["rating"] == 4.6 and row["ratings_count"] == 7808
    assert row["is_buyable"] is True and row["stock"] == 3 and row["minimum_quantity"] == 1
    assert row["best_seller_rank"] == 31 and row["badges"] == ["#31 in Smartphones", "Lowest price in 7 days"]
    assert row["highlights"] == ["256GB", "3692mAh"]
    assert {"name": "Screen Size", "value": "6.3 in"} in row["specifications"]
    assert row["delivery_estimate"] == "Get it Tomorrow"
    assert row["is_express"] is True and row["is_supermall"] is False and row["is_free_delivery_eligible"] is True
    assert row["seller"]["name"] == "CELL TEL POINT"
    assert row["coupon"]["code"] == "ONE" and row["coupon"]["link"] == "https://www.noon.com/uae-en/noon-one-offer-ae/"
    assert len(row["coupon"]["terms"]) == 5 and row["coupons_count"] == 4
    assert row["supermall_offer"] == {"offer_code": "e4004e7d12c2f00c", "price": 3269, "original_price": None,
                                      "discount_percent": None, "currency": "AED",
                                      "delivery_estimate": "GET IN 1 HR 14 MINS"}
    assert row["category_id"] == 20906 and row["catalog_sku"] == "N70211553V-1" and "fbn" in row["flags"]


def test_search_rows_every_key_and_no_markup(search):
    keys = set(search["products"][0])
    for row in search["products"] + search["sponsored_products"]:
        assert set(row) == keys
        assert row["sku"] and row["name"] and row["link"].startswith("https://www.noon.com/uae-en/")
        assert row["currency"] == "AED" and isinstance(row["price"], (int, float))
        for value in (row["delivery_estimate"], row["deal"], *row["badges"], *row["highlights"]):
            assert value is None or ("<" not in value and "" not in value)
    assert any(row["deal"] for row in search["products"])
    assert any(row["seller"]["rating"] for row in search["products"])
    assert any(row["video"] for row in search["products"] + search["sponsored_products"])


def test_search_filters(search):
    by_code = {f["code"]: f for f in search["filters"]}
    assert "category" not in by_code and len(by_code) == 35
    assert by_code["fulfillment"]["param"] == "fulfillment"
    assert [o["code"] for o in by_code["fulfillment"]["options"]] == ["supermall", "express", "global"]
    assert by_code["fulfillment"]["options"][0] == {"code": "supermall", "name": "Supermall",
                                                    "description": "Delivery within 60 mins"}
    assert [o["code"] for o in by_code["delivery_date"]["options"]] == ["today", "tomorrow"]
    assert by_code["price"]["param"] == "min_price / max_price"
    assert (by_code["price"]["min"], by_code["price"]["max"]) == (10, 17585)
    assert (by_code["product_rating"]["min"], by_code["product_rating"]["max"]) == (1.3, 5)
    assert by_code["mobile_storage"]["param"] == "filters" and by_code["mobile_storage"]["type"] == "multiselect"
    assert {"code": "512_gb", "name": "512 GB", "description": None} in by_code["mobile_storage"]["options"]
    assert by_code["partner"]["param"] == "seller" and by_code["partner"]["options"][0]["code"] == "p-9404"
    assert by_code["deal_tag"]["options"][0]["code"] == "yfs-mega"


def test_listing_echo_names_what_the_site_understood():
    echo = P.listing_echo(load("brand_in_category.json"))
    assert echo["brands"] == ["apple"]
    assert echo["categories"] == ["electronics-and-mobiles/mobiles-and-accessories/mobiles-20905"]
    assert echo["sellers"] == [] and echo["filters"] == set()
    assert P.listing_echo(load("seller_products_page_2.json"))["sellers"] == ["p-11365"]
    assert P.listing_echo(load("search_no_rows.json"))["filters"] == {"mobile_storage"}
    assert P.listing_echo({}) == {"categories": [], "brands": [], "sellers": [], "filters": set()}


def test_search_with_no_rows():
    page = P.parse_listing(load("search_no_rows.json"), "ae", "en", 1)
    assert page["products"] == [] and page["sponsored_products"] == []
    assert page["pagination"] == {"page": 1, "items_per_page": 50, "total_pages": 0, "total_count": 0}


def test_a_page_past_the_last_one_is_empty(search):
    # the site repeats its last page there: the rows are dropped, the totals stay
    page = P.parse_listing(load("search_iphone.json"), "ae", "en", 11)
    assert page["products"] == [] and page["sponsored_products"] == []
    assert page["pagination"]["total_pages"] == 10 and page["pagination"]["page"] == 11


def test_search_in_egypt_in_arabic():
    page = P.parse_listing(load("search_iphone_egypt_arabic.json"), "eg", "ar", 1)
    row = page["products"][0]
    assert row["currency"] == "EGP" and row["price"] == 91615.05 and row["original_price"] is None
    assert row["link"].startswith("https://www.noon.com/egypt-ar/") and row["brand"] == "ابل"
    assert page["sponsored_products"] == [] and len(page["products"]) == 50


def test_category_page_and_its_tree():
    payload = load("category_electronics.json")
    page = P.parse_listing(payload, "ae", "en", 1)
    assert page["title"] == "Electronics & Mobiles in UAE"
    assert page["breadcrumbs"] == [{"name": "Electronics & Mobiles", "path": "electronics-and-mobiles",
                                    "link": "https://www.noon.com/uae-en/electronics-and-mobiles/"}]
    assert page["pagination"]["total_pages"] == 50 and page["pagination"]["total_count"] == 8601522
    tree = P.parse_category_tree(payload, "ae", "en")
    assert len(tree) == 1 and tree[0]["path"] == "electronics-and-mobiles" and tree[0]["parent_id"] is None
    mobiles = tree[0]["children"][0]
    assert mobiles == {**mobiles, "name": "Mobiles & Accessories", "id": 16083, "parent_id": 10168,
                       "path": "electronics-and-mobiles/mobiles-and-accessories",
                       "link": "https://www.noon.com/uae-en/electronics-and-mobiles/mobiles-and-accessories/"}
    assert mobiles["children"][0]["children"][0]["name"] == "Cases & Covers"


def test_departments_tree():
    tree = P.parse_category_tree(load("listing_deals_all.json"), "ae", "en")
    assert len(tree) == 16
    assert {"Fashion", "Electronics & Mobiles", "Grocery", "Books"} <= {node["name"] for node in tree}
    assert P.parse_category_tree(load("search_no_rows.json"), "ae", "en") == []
    assert P.parse_category_tree({}, "ae", "en") == []


def test_seller_page_and_brand_page():
    seller = P.parse_listing(load("seller_products_page_2.json"), "ae", "en", 2)
    assert len(seller["products"]) == 10 and seller["pagination"]["total_pages"] == 2
    assert seller["pagination"]["total_count"] == 60
    assert {row["seller"]["name"] for row in seller["products"]} == {"NAH eStore LLC"}
    brand = P.parse_listing(load("brand_in_category.json"), "ae", "en", 1)
    assert {row["brand"] for row in brand["products"]} == {"Apple"} and len(brand["sponsored_products"]) == 1


def test_bulk_keeps_the_order_asked_and_names_what_is_missing():
    asked = ["N70211669V", "N00000000V", "N70211553V"]
    out = P.parse_bulk(load("bulk_one_unknown.json"), asked, "ae", "en")
    assert [row["sku"] for row in out["products"]] == ["N70211669V", "N70211553V"]
    assert out["not_found"] == ["N00000000V"]
    both = P.parse_bulk(load("bulk_two.json"), ["N70211553V", "N70211669V"], "sa", "en")
    assert both["not_found"] == [] and both["products"][0]["currency"] == "SAR"
    assert P.parse_bulk({"hits": []}, ["N1"], "ae", "en") == {"products": [], "not_found": ["N1"]}


def test_related_leaves_the_product_itself_out():
    payload = load("related_N70211544V.json")
    rows = P.parse_related(payload, "N70211544V", "ae", "en")
    assert len(rows) == 87 and "N70211544V" not in {row["sku"] for row in rows}
    assert len(P.parse_related(payload, "N00000000V", "ae", "en")) == 88
    assert P.parse_related({}, "N1", "ae", "en") == []


# ---- one product ----------------------------------------------------------------------

def test_product_identity(iphone):
    assert iphone["sku"] == "N70211544V" and iphone["brand"] == "Apple" and iphone["brand_code"] == "apple"
    assert iphone["name"] == "iPhone 17 Pro Max 256 GB Silver 5G (E-sim only) - Middle East Version"
    assert iphone["slug"] == "iphone-17-pro-max-256-gb-silver-5g-e-sim-only-middle-east-version"
    assert iphone["link"] == f"https://www.noon.com/uae-en/{iphone['slug']}/N70211544V/p/"
    assert iphone["brand_link"] == "https://www.noon.com/uae-en/apple/"
    assert iphone["category_path"] == "electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/smartphones"
    assert iphone["category_id"] == 20906
    assert [crumb["name"] for crumb in iphone["breadcrumbs"]] == ["Electronics & Mobiles", "Mobiles & Accessories",
                                                               "Mobile Phones", "Smartphones"]


def test_product_content(iphone):
    assert iphone["description"].startswith("The innovative design for iPhone 17 Pro Max")
    assert len(iphone["features"]) == 7 and len(iphone["specifications"]) == 27
    assert {"name": "RAM Size", "code": "ram_size", "value": "12 GB"} in iphone["specifications"]
    assert iphone["ai_overview"][0] == {"title": "5088mAh Battery",
                                        "description": "This power cell supports up to 39hr of video playback."}
    assert len(iphone["images"]) == 5 and all(link.endswith(".jpg") for link in iphone["images"])
    assert iphone["rating"] == 4.5 and iphone["ratings_count"] == 39941
    assert iphone["best_seller"] == {"rank": 1, "category": "Smartphones",
                                     "link": "https://www.noon.com/uae-en/best-sellers/smartphones/"}
    assert len(iphone["shipping_notes"]) == 6 and "AED" in iphone["shipping_notes"][0]


def test_product_prices_and_offers(iphone):
    assert (iphone["price"], iphone["original_price"], iphone["discount_percent"], iphone["currency"]) == (4299, 5099, 16, "AED")
    assert iphone["is_available"] is True and iphone["offers_count"] == 10 and len(iphone["offers"]) == 10
    assert iphone["lowest_price"] == 4299 and iphone["highest_price"] == 4849
    assert iphone["variants"] == [{"sku": "N70211544V-1", "name": None, "is_available": True, "offers_count": 10,
                                   "lowest_price": 4299}]
    assert [offer["is_buy_box"] for offer in iphone["offers"]].count(True) == 1
    box = iphone["buy_box"]
    assert box is iphone["offers"][0] and box["offer_code"] == "d4224ff87ab9354d" and box["sku"] == "N70211544V-1"
    assert box["seller"] == {"id": "p-9404", "name": "noon", "link": "https://www.noon.com/uae-en/seller/p-9404/",
                             "logo": box["seller"]["logo"], "rating": 3.8, "ratings_count": 196319,
                             "positive_ratings_percent": 73, "as_described_percent": 80, "partner_since_years": 5,
                             "is_official": True, "badges": []}
    assert box["delivery"] == {"estimate": "GET IN 1 HR 15 MINS", "estimated_date": "2026-11-28",
                               "order_by": "2026-11-28T08:26:00Z", "shipping_fee_note": None, "is_express": False,
                               "is_supermall": True, "is_global": False, "is_marketplace": False,
                               "is_free_delivery_eligible": False}
    assert box["warranty"] == {"code": "12_month_brand", "text": "1 year manufacturer warranty"}
    assert box["returns"]["is_returnable"] is True and box["returns"]["code"] == "returnable_standard"
    assert box["coupons"][0]["code"] == "SAVEBIG" and box["coupons"][0]["is_auto_applied"] is False
    assert box["payment_offers"][0]["name"] == "cobrand" and "AED 429.90" in box["payment_offers"][0]["text"]
    assert box["installments_note"] == "Split in up to 6 payments"
    assert "Easy returns within 14 days" in box["buying_info"] and "High Rated Seller" in box["badges"]
    warned = [offer for offer in iphone["offers"] if offer["stock_warning"]]
    assert warned and warned[0]["stock_warning"] == "Low stock: only 1 left" and warned[0]["stock"] == 1


def test_product_options_and_neighbours(iphone):
    names = [group["code"] for group in iphone["options"]]
    assert names == ["model_name", "color", "internal_memory", "version"]
    model = iphone["options"][0]
    assert model["values"][1] == {"name": "iPhone 17 Pro Max", "sku": "N70211544V", "link": model["values"][1]["link"],
                                  "is_available": True, "is_selected": True}
    assert model["values"][0]["is_selected"] is False and model["guide"] == []
    guide = iphone["options"][3]["guide"]
    assert guide[0]["name"] == "International"
    assert {"name": "Country/Region", "value": "Can be from any region"} in guide[0]["points"]
    assert iphone["buying_options"] == [{"code": "express", "offer_code": "b330e9d9b6d028cb", "price": 4299,
                                         "original_price": 5099, "discount_percent": 16, "currency": "AED",
                                         "delivery_estimate": "Get it Tomorrow"}]
    together = iphone["frequently_bought_together"]
    assert len(together) == 3 and together[0]["sku"] == "N70259009V" and together[0]["brand"] == "Apple"
    assert together[0]["link"].endswith("/N70259009V/p/?o=e82f0628f6c1c4ff")
    assert iphone["newer_model"]["sku"] == "N70432346V" and iphone["newer_model"]["name"].startswith("iPhone 18 Pro Max")


def test_fashion_product_has_a_variant_per_size():
    shoe = P.parse_product(load("product_fashion_sizes.json"), "ae", "en")
    assert len(shoe["variants"]) == 13 and shoe["offers_count"] == 2
    assert shoe["variants"][0] == {"sku": "ZA133E7D109B839C34173Z-1", "name": "40", "is_available": True,
                                   "offers_count": 1, "lowest_price": 193}
    assert shoe["variants"][1]["is_available"] is False and shoe["variants"][1]["lowest_price"] is None
    assert {offer["variant"] for offer in shoe["offers"]} == {"40", "41"}
    assert shoe["size_guide_code"] == "S0005119G" and shoe["fashion_department"] == "men" and shoe["options"] == []
    assert shoe["description"].startswith("The Revolution 8") and "\n- " in shoe["description"]      # HTML read as lines
    assert "<" not in shoe["description"] and shoe["features"] == []


def test_sparse_product():
    phone = P.parse_product(load("product_sparse.json"), "ae", "en")
    assert phone["rating"] is None and phone["ratings_count"] is None and phone["newer_model"] is None
    assert phone["offers_count"] == 1 and phone["original_price"] is None and phone["price"] == 20000
    assert len(phone["content_images"]) == 4 and len(phone["videos"]) == 1 and phone["videos"][0].endswith(".mp4")
    assert phone["best_seller"]["rank"] is None and phone["buying_options"] == []


def test_product_the_country_does_not_sell():
    record = P.parse_product(load("product_no_offers.json"), "sa", "en")
    assert record["sku"] == "N70211544V" and record["name"]
    assert record["is_available"] is False and record["offers"] == [] and record["buy_box"] is None
    assert record["price"] is None and record["lowest_price"] is None and record["currency"] == "SAR"
    assert record["variants"] == [{"sku": "N70211544V-1", "name": None, "is_available": False, "offers_count": 0,
                                   "lowest_price": None}]


def test_book_grocery_and_global_products():
    book = P.parse_product(load("product_book.json"), "ae", "en")
    assert book["brand"] is None and book["description"] is None
    assert book["overview"].startswith("The Number 1 New York Times Bestseller")
    assert {"name": "ISBN 10", "code": "isbn_10", "value": "0593189647"} in book["specifications"]
    milk = P.parse_product(load("product_grocery.json"), "ae", "en")
    assert milk["price"] == 8.4 and milk["original_price"] == 12.32 and milk["videos"][0].endswith("N12279657A.mp4")
    assert milk["offers"][0]["highlights"] == ["1.44L", "AED 0.58/100ml"]
    assert milk["offers"][0]["deal"] == {"text": "Deal", "expires_at": None, "stock_total": None, "stock_left": None}
    assert "Only 4 left in stock" in milk["offers"][0]["nudges"]
    case = P.parse_product(load("product_global_store.json"), "ae", "en")
    fees = next(offer["import_fees"] for offer in case["offers"] if offer["import_fees"])
    assert fees["title"] == "Sourced Globally, Priced Locally"
    assert fees["lines"][-1] == {"label": "Total", "amount": 12, "is_total": True}
    assert any(offer["delivery"]["is_global"] for offer in case["offers"])


def test_egyptian_product_prices_in_pounds():
    record = P.parse_product(load("product_egypt.json"), "eg", "en")
    assert record["currency"] == "EGP" and record["price"] == 91615.05 and record["offers_count"] == 7
    assert record["link"].startswith("https://www.noon.com/egypt-en/")
    assert record["offers"][0]["installments_note"].startswith("Pay 6 monthly payments of EGP")
    assert "<" not in record["description"]


def test_not_found_body_is_not_a_product():
    record = P.parse_product(load("not_found.json"), "ae", "en")
    assert record["sku"] is None and record["offers"] == [] and record["is_available"] is False


# ---- reviews --------------------------------------------------------------------------

def test_reviews_page():
    data = reviews_of("reviews_page_1.html")
    assert data["sku"] == "N70211544V"
    parsed = P.parse_reviews(data["reviewList"], 1)
    assert (parsed["rating"], parsed["ratings_count"], parsed["reviews_count"]) == (4.5, 40815, 4216)
    assert parsed["image_only_reviews_count"] == 19
    assert parsed["breakdown"][0] == {"rating": 5, "count": 33573, "reviews_count": 381, "percent": 82}
    assert [row["rating"] for row in parsed["breakdown"]] == [5, 4, 3, 2, 1]
    assert parsed["languages"] == [{"language": "ar", "count": 295}, {"language": "en", "count": 157}]
    assert parsed["pagination"] == {"page": 1, "items_per_page": 15, "total_pages": 282, "total_count": 4216}
    assert len(parsed["reviews"]) == 15
    first = parsed["reviews"][0]
    assert first["id"] == "873a2327-fd8b-446b-8224-1b673cedfb4c" and first["rating"] == 5
    assert first["title"] == "iPhone 17 Pro Max Silver International Version" and first["author"] == "Anonymous"
    assert first["text"].startswith("The phone is excellent") and "\n\n" in first["text"]
    assert first["date"] == "2026-03-12" and first["language"] == "en" and first["helpful_count"] == 417
    assert first["is_verified_purchase"] is True and first["is_image_only"] is False
    assert first["images"] == ["https://f.nooncdn.com/review/5c1e5da1-cb9d-4a05-bb9e-7c543403857f-1773328142-1.png"]
    assert first["variant_sku"] == "N70211578V"
    assert {"name": "Color", "code": "colour_name", "value": "silver"} in first["variant"]
    assert first["title_translation"].startswith("آيفون") and first["text_translation"]


def test_reviews_page_filtered_past_the_end_and_without_reviews():
    one_star = P.parse_reviews(reviews_of("reviews_page_one_star.html")["reviewList"], 1)
    assert {row["rating"] for row in one_star["reviews"]} == {1}
    assert one_star["pagination"]["total_pages"] == 44 and one_star["pagination"]["total_count"] == 646
    past = P.parse_reviews(reviews_of("reviews_page_past_end.html")["reviewList"], 9999)
    assert past["reviews"] == [] and past["pagination"]["total_pages"] == 282 and past["rating"] == 4.5
    none = P.parse_reviews(reviews_of("reviews_page_no_reviews.html")["reviewList"], 1)
    assert none["reviews"] == [] and none["rating"] is None and none["breakdown"] == []
    assert none["pagination"] == {"page": 1, "items_per_page": 15, "total_pages": 0, "total_count": 0}
    # a narrowed list has pages but no exact total
    assert P.parse_reviews(reviews_of("reviews_page_1.html")["reviewList"], 1, exact_total=False)["pagination"]["total_count"] is None


def test_a_page_that_is_not_a_reviews_page_has_no_review_data():
    assert reviews_of("blocked_access_denied.html") is None
    assert P.reviews_page_data([]) is None and P.reviews_page_data(None) is None
    assert P.reviews_page_data([("__root__", {"language": "en-AE"})]) is None


def test_reviews_list_call_parses_like_the_page():
    parsed = P.parse_reviews(load("reviews_list_N70211544V.json"), 1)
    assert len(parsed["reviews"]) == 10 and parsed["pagination"]["items_per_page"] == 10
    assert parsed["reviews"][0]["id"] == "873a2327-fd8b-446b-8224-1b673cedfb4c"
    assert set(parsed["reviews"][0]) == set(P.parse_reviews(reviews_of("reviews_page_1.html")["reviewList"], 1)["reviews"][0])
    empty = P.parse_reviews(load("reviews_list_none.json"), 1)
    assert empty["reviews"] == [] and empty["pagination"]["total_count"] == 0


def test_review_summary():
    lines = P.parse_review_summary(load("review_summary.json"))
    assert len(lines) == 4 and lines[0].startswith("The flagship performance")
    assert P.parse_review_summary({"showSummary": False, "reviewsSummary": ["x"]}) == []
    assert P.parse_review_summary(None) == [] and P.parse_review_summary({}) == []


# ---- sellers --------------------------------------------------------------------------

def test_seller_profile():
    seller = P.parse_seller(load("seller_p_11365.json"), "p-11365", "ae", "en")
    assert seller["id"] == "p-11365" and seller["name"] == "NAH eStore LLC"
    assert seller["link"] == "https://www.noon.com/uae-en/seller/p-11365/"
    assert seller["seller_since"] == "2018-03" and seller["logo"] is None
    assert (seller["rating"], seller["ratings_count"], seller["positive_ratings_percent"]) == (4.9, 122, 56)
    assert seller["customers_last_90_days"] == "10+" and seller["reviews_count"] == 23
    assert seller["metrics"] == [{"name": "Product as Described", "code": "as_described_rate", "percent": 70}]
    assert seller["rating_breakdown"][0] == {"rating": 5, "count": 63, "reviews_count": 20, "percent": 52}
    assert seller["reviews_count_by_language"] == [{"language": "en", "count": 18}, {"language": "ar", "count": 5}]
    latest = seller["latest_reviews"]
    assert len(latest) == len({row["id"] for row in latest}) == 6
    assert latest[0] == {"id": 11990487, "text": latest[0]["text"], "rating": 5, "author": "anonymous",
                         "date": "2025-07-20", "posted_at": "2025-07-20T11:27:39Z", "language": "ar"}
    for hidden in ("email", "phone", "legal_name", "location"):
        assert hidden not in seller


def test_big_seller_profile_carries_its_logo():
    noon = P.parse_seller(load("seller_p_9404.json"), "p-9404", "ae", "en")
    assert noon["name"] == "noon" and noon["seller_since"] == "2020-12" and noon["ratings_count"] == 196319
    assert noon["logo"].startswith("https://p.nooncdn.com/reviews-partners/partner_assets/9404/logo_ae")
    assert noon["customers_last_90_days"] == "973K+"


def test_seller_reviews():
    parsed = P.parse_seller_reviews(load("seller_reviews_p_11365.json"), 1, 10)
    assert (parsed["rating"], parsed["ratings_count"], parsed["reviews_count"]) == (4.9, 122, 23)
    assert parsed["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": 3, "total_count": 23}
    first = parsed["reviews"][0]
    assert first["id"] == 11990487 and first["rating"] == 5 and first["date"] == "2025-07-20" and first["language"] == "ar"
    assert first["text_translation"].startswith("It's nice like the ixus285") and "posted_at" not in first
    assert parsed["languages"] == [{"language": "en", "count": 18}, {"language": "ar", "count": 5}]


def test_seller_reviews_unknown_seller_and_past_the_end():
    unknown = P.parse_seller_reviews(load("seller_reviews_unknown.json"), 1, 10)
    assert unknown["reviews"] == [] and unknown["rating"] is None
    assert unknown["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": 0, "total_count": 0}
    past = P.parse_seller_reviews(load("seller_reviews_past_end.json"), 999999, 10)
    assert past["reviews"] == [] and past["pagination"]["total_pages"] > 13000 and past["rating"]
    assert P.parse_seller_reviews(load("seller_reviews_p_11365.json"), 1, 10, exact_total=False)["pagination"]["total_count"] is None


# ---- suggestions and brands -----------------------------------------------------------

def test_suggestions():
    rows = P.parse_suggestions(load("suggestions_iphone.json"))
    assert len(rows) == 10 and rows[0]["query"] == "iphone 18 pro max 256"
    assert rows[0]["image"].startswith("https://f.nooncdn.com/p/pzsku/") and set(rows[0]) == {"query", "image"}
    assert P.parse_suggestions(load("suggestions_none.json")) == [] and P.parse_suggestions(None) == []


def test_brand_directory_and_brand_search():
    brands, popular, last = P.parse_brands(load("brands_page_1.json"), "ae", "en")
    assert len(brands) == 50 and len(popular) == 12 and last is False
    assert brands[0] == {"code": "bounds", "name": "BOUNDS", "link": "https://www.noon.com/uae-en/bounds/",
                         "products_count": None}                       # the directory sends no counts
    assert {"code": "adidas", "name": "Adidas", "link": "https://www.noon.com/uae-en/adidas/", "products_count": None} in popular
    found, popular, last = P.parse_brands(load("brands_search_sam.json"), "sa", "ar")
    assert len(found) == 100 and popular == [] and last is False
    assert found[1] == {"code": "abdul_samad_al_qurashi", "name": "Abdul Samad Al Qurashi",
                        "link": "https://www.noon.com/saudi-ar/abdul_samad_al_qurashi/", "products_count": 204}
    assert P.parse_brands(load("brands_search_none.json"), "ae", "en") == ([], [], True)
    assert P.parse_brands(load("brands_past_end.json"), "ae", "en") == ([], [], True)
