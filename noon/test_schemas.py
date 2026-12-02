"""Offline tests for the /noon/* request schemas and the reference resolvers.

    python -m pytest noon/test_schemas.py -q
"""
import os
import sys

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from noon import refs, schemas  # noqa: E402
from schema_fields import load_query  # noqa: E402

PRODUCT_LINK = ("https://www.noon.com/saudi-ar/iphone-17-pro-max-256-gb-silver-5g-e-sim-only-middle-east-version/"
                "N70211544V/p/?o=d4224ff87ab9354d")


def errors(schema, query):
    data, body = load_query(schema, query)
    assert data is None, f"{query} was accepted: {data}"
    return body


# ---- resolvers ------------------------------------------------------------------------

@pytest.mark.parametrize("value,expected", [
    ("N70211544V", "N70211544V"),
    ("n70211544v", "N70211544V"),
    (" N53433246A ", "N53433246A"),
    ("ZA133E7D109B839C34173Z", "ZA133E7D109B839C34173Z"),
    ("za133e7d109b839c34173z", "ZA133E7D109B839C34173Z"),
    (PRODUCT_LINK, "N70211544V"),
    ("https://www.noon.com/uae-en/x/N70211553V/p", "N70211553V"),
    ("noon.com/uae-en/x/N70211553V/p/", "N70211553V"),
    ("https://www.noon.com/uae-en/customer-reviews/some-slug/N70211544V/?page=2", "N70211544V"),
])
def test_resolve_product(value, expected):
    assert refs.resolve_product(value) == expected


@pytest.mark.parametrize("value", ["", "iphone", "N70211544V-1", "12345", "https://www.noon.com/uae-en/apple/",
                                   "https://www.amazon.ae/dp/B0CHX1W1XY", "https://noon.com.evil.example/x/N70211544V/p/"])
def test_resolve_product_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_product(value)


def test_resolve_skus():
    assert refs.resolve_skus("N70211544V, n70211553v,N70211544V") == ["N70211544V", "N70211553V"]
    assert refs.resolve_skus(f"{PRODUCT_LINK},N70211553V") == ["N70211544V", "N70211553V"]
    for bad in ("", " , ", "N70211544V,not a sku"):
        with pytest.raises(ValueError):
            refs.resolve_skus(bad)
    with pytest.raises(ValueError, match="At most 200"):
        refs.resolve_skus(",".join(f"N{number:08d}V" for number in range(201)))
    assert len(refs.resolve_skus(",".join(f"N{number:08d}V" for number in range(200)))) == 200


@pytest.mark.parametrize("value,expected", [
    ("p-11365", "p-11365"), ("P_11365", "p-11365"), ("11365", "p-11365"), ("p11365", "p-11365"),
    ("https://www.noon.com/uae-en/seller/p-11365/", "p-11365"),
    ("https://www.noon.com/saudi-ar/p-9404/electronics-and-mobiles/", "p-9404"),
])
def test_resolve_seller(value, expected):
    assert refs.resolve_seller(value) == expected


@pytest.mark.parametrize("value", ["", "noon", "p-", "https://www.noon.com/uae-en/apple/", "https://example.com/seller/p-1/"])
def test_resolve_seller_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_seller(value)


def test_seller_forms():
    assert refs.seller_number("p-11365") == 11365 and refs.seller_filter("p-11365") == "p_11365"
    assert refs.seller_from_code("p_9404") == "p-9404" and refs.seller_from_code("apple") is None


@pytest.mark.parametrize("value,expected", [
    ("electronics-and-mobiles", "electronics-and-mobiles"),
    ("/electronics-and-mobiles/mobiles-and-accessories/", "electronics-and-mobiles/mobiles-and-accessories"),
    # the site's own codes are kept as they are: some carry capitals, spaces, "&" or parentheses
    ("fashion/men-31225/shoes-17421/loafers-and-Moccasins-23293", "fashion/men-31225/shoes-17421/loafers-and-Moccasins-23293"),
    ("grocery-store/Herbs & Spices/pepper", "grocery-store/Herbs & Spices/pepper"),
    ("tools-and-home-improvement/safety-and-security/flashlights/handheld-(standard)-flashlights",
     "tools-and-home-improvement/safety-and-security/flashlights/handheld-(standard)-flashlights"),
    ("https://www.noon.com/uae-en/grocery-store/Herbs%20&%20Spices/", "grocery-store/Herbs & Spices"),      # the site's own href
    ("https://www.noon.com/uae-en/books/childrens-books/adventure-YFC/", "books/childrens-books/adventure-YFC"),
    ("electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/feature_phones",
     "electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/feature_phones"),
    ("https://www.noon.com/uae-en/electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/?page=2",
     "electronics-and-mobiles/mobiles-and-accessories/mobiles-20905"),
    ("https://www.noon.com/egypt-ar/fashion/", "fashion"),
])
def test_resolve_category(value, expected):
    assert refs.resolve_category(value) == expected


@pytest.mark.parametrize("value", ["", "Not A Path!", "search", "https://www.noon.com/uae-en/search/?q=x",
                                   "https://www.noon.com/uae-en/", PRODUCT_LINK, "p-9404", "https://example.com/fashion/"])
def test_resolve_category_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_category(value)


def test_resolve_brand_and_brands():
    assert refs.resolve_brand("Apple") == "apple" and refs.resolve_brand("anne klein") == "anne_klein"
    assert refs.resolve_brand("https://www.noon.com/uae-en/apple/") == "apple"
    assert refs.resolve_brand("https://www.noon.com/uae-en/electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/apple/") == "apple"
    assert refs.resolve_brands("apple, Samsung,apple") == ["apple", "samsung"]
    assert refs.resolve_brand("https://www.noon.com/uae-en/Apple/") == "apple"       # a brand code is lower case
    for bad in ("", "a/b", "https://www.noon.com/uae-en/search/?q=x"):
        with pytest.raises(ValueError):
            refs.resolve_brand(bad)
    with pytest.raises(ValueError):
        refs.resolve_brands(",".join(f"brand{number}" for number in range(11)))


def test_resolve_filters():
    assert refs.resolve_filters("mobile_storage:512_gb, colour_family:black") == [["colour_family", "black"],
                                                                                  ["mobile_storage", "512_gb"]]
    assert refs.resolve_filters("is_fbn:1") == [["is_fbn", "1"]]
    with pytest.raises(ValueError, match="code:value"):
        refs.resolve_filters("mobile_storage")
    with pytest.raises(ValueError, match="param of its own: brand"):
        refs.resolve_filters("brand:apple")
    with pytest.raises(ValueError, match="min_price / max_price"):
        refs.resolve_filters("price:100")
    with pytest.raises(ValueError):
        refs.resolve_filters(",".join(f"facet_{number}:x" for number in range(13)))


def test_resolve_deal_takes_the_codes_the_site_lists():
    # the deal_tag filter of the deals listing on 2026-12-02 (fixtures/listing_deals_all.json.gz)
    for code in ("11.11 mega deal", "bds-tag", "deals-generic", "lifestyle-tag", "mega-deal", "yfs-deal-bau", "yfs-mega"):
        assert refs.resolve_deal(code) == code
    assert refs.resolve_deal(" YFS-Mega ") == "yfs-mega"
    for bad in ("", "bad deal!", "a/b", ".hidden"):
        with pytest.raises(ValueError):
            refs.resolve_deal(bad)


def test_links_and_storefronts():
    assert refs.storefront("ae", "en") == "uae-en" and refs.storefront("sa", "ar") == "saudi-ar"
    assert refs.locale("kw", "en") == "en-kw" and refs.currency("om") == "OMR"
    assert refs.link_storefront(PRODUCT_LINK) == ("sa", "ar")
    assert refs.link_storefront("https://www.noon.com/") == (None, None) and refs.link_storefront("iphone") == (None, None)
    assert refs.product_link("ae", "en", "some-slug", "N1", "abc") == "https://www.noon.com/uae-en/some-slug/N1/p/?o=abc"
    assert refs.product_link("ae", "en", None, "N1") == "https://www.noon.com/uae-en/product/N1/p/"
    assert refs.product_link("ae", "en", "x", None) is None
    assert refs.reviews_path("eg", "ar", "slug", "N1") == "/egypt-ar/customer-reviews/slug/N1/"
    assert refs.image_link("pzsku/Z1/45/_/1/abc") == "https://f.nooncdn.com/p/pzsku/Z1/45/_/1/abc.jpg"
    assert refs.image_link("https://f.nooncdn.com/p/x.jpg") == "https://f.nooncdn.com/p/x.jpg" and refs.image_link(None) is None
    assert refs.seller_link("ae", "en", "p-1") == "https://www.noon.com/uae-en/seller/p-1/"
    assert refs.category_link("bh", "en", "/fashion") == "https://www.noon.com/bahrain-en/fashion/"
    assert refs.category_link("ae", "en", "grocery-store/Herbs & Spices") == (
        "https://www.noon.com/uae-en/grocery-store/Herbs%20&%20Spices/")          # as the site's own links write it
    assert refs.catalog_query([("q", "air fryer"), ("f[brand][]", "apple"), ("skip", None)]) == "q=air%20fryer&f[brand][]=apple"
    # every country sends its own zone; the four served from the UAE catalog say so
    assert {refs.COUNTRIES[code]["headers"]["x-mp-country"] for code in ("kw", "qa", "bh", "om")} == {"ae"}
    assert refs.COUNTRIES["sa"]["headers"]["x-mp-country"] == "sa" and len(refs.COUNTRIES) == 7


def test_listing_link_params():
    link = ("https://www.noon.com/saudi-ar/electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/"
            "?q=case&f[brand][]=apple&f[brand][]=samsung&f[price][min]=100&f[price][max]=900&f[product_rating][min]=4"
            "&f[fulfillment][]=rocket&f[delivery_date][]=ndd&f[mobile_storage][]=512_gb&f[partner][]=p_9404"
            "&sort[by]=price&sort[dir]=asc&page=3")
    assert refs.listing_link_params(link) == {
        "country": "sa", "language": "ar", "category": "electronics-and-mobiles/mobiles-and-accessories/mobiles-20905",
        "query": "case", "page": "3", "sort": "price_low", "brand": "apple,samsung", "min_price": "100",
        "max_price": "900", "min_rating": "4", "fulfillment": "supermall", "delivery": "tomorrow",
        "seller": "p-9404", "filters": "mobile_storage:512_gb"}
    assert refs.listing_link_params("https://www.noon.com/uae-en/search/?q=iphone") == {
        "country": "ae", "language": "en", "query": "iphone"}
    assert refs.listing_link_params("https://www.noon.com/uae-en/electronics-and-mobiles/apple/", "brand") == {
        "country": "ae", "language": "en", "brand": "apple", "category": "electronics-and-mobiles"}
    assert refs.listing_link_params("https://www.noon.com/uae-en/grocery-store/Herbs%20&%20Spices/Search/?q=salt") == {
        "country": "ae", "language": "en", "category": "grocery-store/Herbs & Spices", "query": "salt"}
    assert refs.listing_link_params("https://www.noon.com/uae-en/seller/p-11365/") == {
        "country": "ae", "language": "en", "seller": "p-11365"}
    assert refs.listing_link_params("https://www.noon.com/uae-en/p-9404/electronics-and-mobiles/") == {
        "country": "ae", "language": "en", "seller": "p-9404", "category": "electronics-and-mobiles"}
    assert refs.listing_link_params("iphone") is None and refs.listing_link_params("https://example.com/search?q=x") is None


# ---- products/search ------------------------------------------------------------------

def test_search_defaults():
    assert schemas.ProductsSearchSchema().load({"query": " iphone  17 "}) == {
        "query": "iphone 17", "category": None, "brand": None, "seller": None, "country": "ae", "language": "en",
        "page": 1, "sort": "recommended", "min_price": None, "max_price": None, "min_rating": None,
        "fulfillment": None, "delivery": None, "deal": None, "price_drop": None, "new_arrivals": None, "filters": None}


def test_search_full():
    loaded = schemas.ProductsSearchSchema().load({
        "query": "iphone", "category": "https://www.noon.com/uae-en/electronics-and-mobiles/", "brand": "Apple, samsung",
        "seller": "9404", "country": "SA", "language": "AR", "page": "3", "sort": "Price_Low", "min_price": "100",
        "max_price": "900.5", "min_rating": "4", "fulfillment": "supermall", "delivery": "today", "deal": "YFS-mega",
        "price_drop": "30_days", "new_arrivals": "7_days", "filters": "mobile_storage:512_gb"})
    assert loaded == {
        "query": "iphone", "category": "electronics-and-mobiles", "brand": ["apple", "samsung"], "seller": "p-9404",
        "country": "sa", "language": "ar", "page": 3, "sort": "price_low", "min_price": 100.0, "max_price": 900.5,
        "min_rating": 4.0, "fulfillment": "rocket", "delivery": "sdd", "deal": "yfs-mega", "price_drop": "30_days",
        "new_arrivals": "7_days", "filters": [["mobile_storage", "512_gb"]]}


def test_search_link_sets_what_the_caller_left_out():
    link = "https://www.noon.com/saudi-en/search/?q=iphone&f[brand][]=apple&sort[by]=price&sort[dir]=asc&f[price][max]=3000"
    loaded = schemas.ProductsSearchSchema().load({"query": link})
    assert (loaded["query"], loaded["country"], loaded["language"]) == ("iphone", "sa", "en")
    assert loaded["brand"] == ["apple"] and loaded["sort"] == "price_low" and loaded["max_price"] == 3000.0
    # an explicit param wins over the link's
    loaded = schemas.ProductsSearchSchema().load({"query": link, "country": "ae", "sort": "rating", "brand": "samsung"})
    assert (loaded["country"], loaded["sort"], loaded["brand"]) == ("ae", "rating", ["samsung"])
    # a category link with a search text is a search inside that category
    loaded = schemas.ProductsSearchSchema().load({"query": "https://www.noon.com/uae-en/electronics-and-mobiles/?q=case"})
    assert (loaded["query"], loaded["category"]) == ("case", "electronics-and-mobiles")
    assert "names no query" in errors(schemas.ProductsSearchSchema, {"query": "https://www.noon.com/uae-en/apple/"})["error"]


@pytest.mark.parametrize("sort", list(refs.SORTS))
def test_every_sort_is_accepted(sort):
    assert schemas.ProductsSearchSchema().load({"query": "x", "sort": sort})["sort"] == sort


@pytest.mark.parametrize("params,field", [
    ({}, "query"),
    ({"query": ""}, "query"),
    ({"query": "x", "sort": "discount"}, "sort"),
    ({"query": "x", "country": "us"}, "country"),
    ({"query": "x", "language": "fr"}, "language"),
    ({"query": "x", "page": "0"}, "page"),
    ({"query": "x", "page": "51"}, "page"),
    ({"query": "x", "min_price": "-1"}, "min_price"),
    ({"query": "x", "min_price": "300", "max_price": "100"}, "min_price"),
    ({"query": "x", "min_rating": "6"}, "min_rating"),
    ({"query": "x", "fulfillment": "pigeon"}, "fulfillment"),
    ({"query": "x", "delivery": "yesterday"}, "delivery"),
    ({"query": "x", "price_drop": "1_day"}, "price_drop"),
    ({"query": "x", "new_arrivals": "90_days"}, "new_arrivals"),
    ({"query": "x", "filters": "brand:apple"}, "filters"),
    ({"query": "x", "filters": "no-colon"}, "filters"),
    ({"query": "x", "seller": "noon"}, "seller"),
    ({"query": "x", "category": "Not A Path!"}, "category"),
    ({"query": "x", "deal": "bad deal!"}, "deal"),
    ({"query": "x", "limit": "200"}, "limit"),
    ({"query": "x", "url": "https://www.noon.com"}, "url"),
])
def test_search_rejects(params, field):
    body = errors(schemas.ProductsSearchSchema, params)
    assert field in body["errors"] and field in body["error"]


# ---- the other result pages -----------------------------------------------------------

def test_category_products():
    loaded = schemas.CategoryProductsSchema().load({"category": "electronics-and-mobiles/"})
    assert loaded["category"] == "electronics-and-mobiles" and loaded["query"] is None and loaded["page"] == 1
    link = "https://www.noon.com/uae-en/fashion/men-31225/shoes-17421/loafers-and-Moccasins-23293/?f[brand][]=aldo"
    loaded = schemas.CategoryProductsSchema().load({"category": link})          # a category code keeps its capitals
    assert (loaded["category"], loaded["brand"]) == ("fashion/men-31225/shoes-17421/loafers-and-Moccasins-23293", ["aldo"])
    link = "https://www.noon.com/kuwait-en/electronics-and-mobiles/mobiles-and-accessories/?f[brand][]=samsung&page=2"
    loaded = schemas.CategoryProductsSchema().load({"category": link})
    assert loaded["category"] == "electronics-and-mobiles/mobiles-and-accessories"
    assert (loaded["country"], loaded["brand"], loaded["page"]) == ("kw", ["samsung"], 2)
    assert "category" in errors(schemas.CategoryProductsSchema, {})["errors"]
    assert "category" in errors(schemas.CategoryProductsSchema, {"category": "https://www.noon.com/uae-en/search/?q=x"})["errors"]


def test_brand_products():
    assert schemas.BrandProductsSchema().load({"brand": "Apple"})["brand"] == "apple"
    loaded = schemas.BrandProductsSchema().load(
        {"brand": "https://www.noon.com/uae-en/electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/apple/"})
    assert loaded["brand"] == "apple"
    assert loaded["category"] == "electronics-and-mobiles/mobiles-and-accessories/mobiles-20905"
    assert "brand" in errors(schemas.BrandProductsSchema, {"brand": "a/b"})["errors"]
    assert "brand" in errors(schemas.BrandProductsSchema, {"brand": "apple,samsung"})["errors"]      # one brand page at a time


def test_seller_products():
    loaded = schemas.SellerProductsSchema().load({"seller": "https://www.noon.com/saudi-en/seller/p-9404/", "brand": "apple"})
    assert (loaded["seller"], loaded["country"], loaded["brand"]) == ("p-9404", "sa", ["apple"])
    loaded = schemas.SellerProductsSchema().load({"seller": "https://www.noon.com/uae-en/p-9404/electronics-and-mobiles/?q=iphone"})
    assert (loaded["seller"], loaded["category"], loaded["query"]) == ("p-9404", "electronics-and-mobiles", "iphone")
    assert "seller" in errors(schemas.SellerProductsSchema, {"seller": "https://www.noon.com/uae-en/apple/"})["errors"]


# ---- products -------------------------------------------------------------------------

def test_product_schema():
    assert schemas.ProductSchema().load({"sku": "n70211544v"}) == {"sku": "N70211544V", "country": "ae", "language": "en"}
    assert schemas.ProductSchema().load({"sku": PRODUCT_LINK}) == {"sku": "N70211544V", "country": "sa", "language": "ar"}
    assert schemas.ProductSchema().load({"sku": PRODUCT_LINK, "country": "eg"})["country"] == "eg"
    for bad in ({}, {"sku": ""}, {"sku": "x"}, {"sku": "https://www.amazon.ae/dp/B0CHX1W1XY"}, {"sku": "N70211544V", "id": "1"}):
        with pytest.raises(ValidationError):
            schemas.ProductSchema().load(bad)
    assert "noon.com link" in errors(schemas.ProductSchema, {"sku": "https://www.amazon.ae/dp/B0CHX1W1XY"})["error"]


def test_bulk_schema():
    loaded = schemas.ProductsBulkSchema().load({"skus": "N70211544V, n70211553v", "country": "sa"})
    assert loaded == {"skus": ["N70211544V", "N70211553V"], "country": "sa", "language": "en"}
    assert "skus" in errors(schemas.ProductsBulkSchema, {"skus": "N70211544V,bad sku"})["errors"]
    assert "skus" in errors(schemas.ProductsBulkSchema, {})["errors"]


def test_reviews_schema():
    assert schemas.ProductReviewsSchema().load({"sku": "N70211544V"}) == {
        "sku": "N70211544V", "country": "ae", "language": "en", "page": 1, "sort": "helpful", "ratings": None,
        "with_images": None, "all_variants": None}
    loaded = schemas.ProductReviewsSchema().load({"sku": PRODUCT_LINK, "page": "3", "sort": "Newest", "ratings": "2, 1,2",
                                                  "with_images": "true", "all_variants": "false"})
    assert loaded == {"sku": "N70211544V", "country": "sa", "language": "ar", "page": 3, "sort": "time",
                      "ratings": [1, 2], "with_images": True, "all_variants": False}
    assert schemas.ProductReviewsSchema().load({"sku": "N70211544V", "sort": "highest"})["sort"] == "high"
    assert schemas.ProductReviewsSchema().load({"sku": "N70211544V", "sort": "lowest"})["sort"] == "low"
    assert schemas.ProductReviewsSchema().load({"sku": "N70211544V", "ratings": "5,4,3,2,1"})["ratings"] is None
    for bad, field in (({"sku": "N70211544V", "sort": "oldest"}, "sort"), ({"sku": "N70211544V", "ratings": "6"}, "ratings"),
                       ({"sku": "N70211544V", "ratings": "good"}, "ratings"), ({"sku": "N70211544V", "with_images": "maybe"}, "with_images"),
                       ({"sku": "N70211544V", "page": "5001"}, "page"), ({"sku": "N70211544V", "per_page": "100"}, "per_page")):
        assert field in errors(schemas.ProductReviewsSchema, bad)["errors"]


# ---- categories, brands, sellers, suggestions -----------------------------------------

def test_categories_list_schema():
    assert schemas.CategoriesListSchema().load({}) == {"category": None, "country": "ae", "language": "en"}
    loaded = schemas.CategoriesListSchema().load({"category": "https://www.noon.com/saudi-ar/fashion/"})
    assert loaded == {"category": "fashion", "country": "sa", "language": "ar"}
    assert "category" in errors(schemas.CategoriesListSchema, {"category": "Not A Path!"})["errors"]


def test_brands_list_schema():
    assert schemas.BrandsListSchema().load({}) == {"query": None, "page": 1, "country": "ae", "language": "en"}
    assert schemas.BrandsListSchema().load({"query": " sam ", "page": "2"})["query"] == "sam"
    assert "page" in errors(schemas.BrandsListSchema, {"page": "0"})["errors"]
    assert "query" in errors(schemas.BrandsListSchema, {"query": "x" * 81})["errors"]


def test_seller_schemas():
    assert schemas.SellerSchema().load({"seller": "11365"}) == {"seller": "p-11365", "country": "ae", "language": "en"}
    assert schemas.SellerSchema().load({"seller": "https://www.noon.com/egypt-ar/seller/p-9404/"}) == {
        "seller": "p-9404", "country": "eg", "language": "ar"}
    assert "seller" in errors(schemas.SellerSchema, {"seller": "noon"})["errors"]
    assert schemas.SellerReviewsSchema().load({"seller": "p-11365"}) == {
        "seller": "p-11365", "country": "ae", "language": "en", "page": 1, "per_page": 10, "sort": "time",
        "ratings": None, "review_language": None}
    loaded = schemas.SellerReviewsSchema().load({"seller": "p-9404", "per_page": "100", "sort": "lowest", "ratings": "1",
                                                 "review_language": "AR", "page": "7"})
    assert (loaded["per_page"], loaded["sort"], loaded["ratings"], loaded["review_language"], loaded["page"]) == (100, "low", [1], "ar", 7)
    assert schemas.SellerReviewsSchema().load({"seller": "p-9404", "sort": "newest"})["sort"] == "time"
    for bad, field in (({"seller": "p-1", "per_page": "101"}, "per_page"), ({"seller": "p-1", "sort": "time"}, "sort"),
                       ({"seller": "p-1", "review_language": "fr"}, "review_language")):
        assert field in errors(schemas.SellerReviewsSchema, bad)["errors"]


def test_suggestions_schema():
    assert schemas.SuggestionsSchema().load({"query": "ايفون", "country": "sa", "language": "ar"}) == {
        "query": "ايفون", "country": "sa", "language": "ar"}
    assert "query" in errors(schemas.SuggestionsSchema, {"query": ""})["errors"]
    assert "query" in errors(schemas.SuggestionsSchema, {"query": "x" * 101})["errors"]


def test_every_field_says_what_it_takes():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and name.endswith("Schema") and not name.startswith("_"):
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name} has no description"
