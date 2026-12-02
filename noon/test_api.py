"""Offline tests for the /noon/* endpoint functions: which call each one makes,
what it does with the site's echo, and how reviews fall back. The transport
is replaced by fixtures; the cache is off (no storage in a test run).

    python -m pytest noon/test_api.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from noon import api, fetch  # noqa: E402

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


@pytest.fixture(autouse=True)
def no_cache(monkeypatch):
    monkeypatch.setattr(api, "cached_call", lambda namespace, data, fn, ttl, **kw: fn(**data))


@pytest.fixture
def listing(monkeypatch):
    """fetch_listing answers `payload`; the calls it got are recorded."""
    calls = []

    def install(payload):
        def fake(country, language, path, pairs, page=1):
            calls.append({"country": country, "language": language, "path": path, "pairs": list(pairs), "page": page})
            if isinstance(payload, Exception):
                raise payload
            return payload
        monkeypatch.setattr(fetch, "fetch_listing", fake)
        return calls
    return install


SEARCH = {"country": "ae", "language": "en", "page": 1}


# ---- result pages ---------------------------------------------------------------------

def test_search_writes_the_filters_the_way_the_sites_links_do(listing):
    calls = listing(load("search_no_rows.json"))
    out = api.products_search(query="iphone", category=None, brand=["apple", "samsung"], seller="p-9404", sort="price_low",
                              min_price=100.0, max_price=900.5, min_rating=4.0, fulfillment="rocket", delivery="ndd",
                              deal="yfs-mega", price_drop="30_days", new_arrivals="7_days",
                              filters=[["mobile_storage", "512_gb"]], **SEARCH)
    assert calls[0]["path"] == "search" and calls[0]["page"] == 1
    assert calls[0]["pairs"] == [
        ("q", "iphone"), ("f[brand][]", "apple"), ("f[brand][]", "samsung"), ("f[partner][]", "p_9404"),
        ("f[price][min]", 100), ("f[price][max]", 900.5), ("f[product_rating][min]", 4), ("f[fulfillment][]", "rocket"),
        ("f[delivery_date][]", "ndd"), ("f[deal_tag][]", "yfs-mega"), ("f[min_offer_price][]", "30_days"),
        ("f[new_arrivals][]", "7_days"), ("f[mobile_storage][]", "512_gb"), ("sort[by]", "price"), ("sort[dir]", "asc")]
    assert list(out)[:5] == ["query", "category", "country", "language", "currency"]
    assert out["currency"] == "AED" and out["products"] == [] and out["pagination"]["total_count"] == 0


def test_the_default_sort_sends_no_sort(listing):
    calls = listing(load("search_iphone.json"))
    out = api.products_search(query="iphone", sort="recommended", **SEARCH)
    assert calls[0]["pairs"] == [("q", "iphone")]
    assert len(out["products"]) == 50 and out["pagination"]["total_pages"] == 10


def test_a_filter_the_listing_does_not_have_is_a_400(listing):
    listing(load("search_iphone.json"))                 # the site dropped the filter: its echo names none
    with pytest.raises(fetch.NoonBadRequest, match="no filter 'nonsense_facet'"):
        api.products_search(query="iphone", filters=[["nonsense_facet", "x"]], **SEARCH)


def test_a_category_the_site_did_not_recognise_is_a_404(listing):
    listing(load("search_iphone.json"))                 # answered as the plain search: its echo names no category
    with pytest.raises(fetch.NoonNotFound, match="category 'nonexistent-category-xyz' not found"):
        api.products_search(query="iphone", category="nonexistent-category-xyz", **SEARCH)
    listing(fetch.NoonNotFound("listing 'x' not found"))
    with pytest.raises(fetch.NoonNotFound, match=r"category 'x' not found on noon \(United Arab Emirates\)"):
        api.category_products(category="x", **SEARCH)


def test_category_brand_and_seller_pages_pick_their_path(listing):
    calls = listing(load("category_electronics.json"))
    out = api.category_products(category="electronics-and-mobiles", query="case", brand=["apple"], **SEARCH)
    assert calls[-1]["path"] == "electronics-and-mobiles" and calls[-1]["pairs"] == [("q", "case"), ("f[brand][]", "apple")]
    assert out["category"] == "electronics-and-mobiles" and out["breadcrumbs"][0]["name"] == "Electronics & Mobiles"

    calls = listing(load("brand_in_category.json"))
    category = "electronics-and-mobiles/mobiles-and-accessories/mobiles-20905"
    out = api.brand_products(brand="apple", category=category, **SEARCH)
    assert calls[-1]["path"] == f"{category}/apple" and out["brand"] == "apple" and len(out["products"]) == 50
    with pytest.raises(fetch.NoonNotFound, match="brand 'samsung' not found"):
        api.brand_products(brand="samsung", category=category, **SEARCH)       # the echo names apple

    calls = listing(load("seller_products_page_2.json"))
    out = api.seller_products(seller="p-11365", country="ae", language="en", page=2)
    assert calls[-1]["path"] == "p-11365" and calls[-1]["page"] == 2 and len(out["products"]) == 10
    with pytest.raises(fetch.NoonNotFound, match="seller p-1 not found"):
        api.seller_products(seller="p-1", country="ae", language="en", page=1)


def test_a_category_is_known_by_its_code_whatever_the_case(listing):
    # some of the site's category codes carry capitals; the echo is compared without regard to case
    payload = load("brand_in_category.json")
    payload["search"]["category"] = ["fashion/men-31225/shoes-17421/loafers-and-Moccasins-23293"]
    calls = listing(payload)
    out = api.category_products(category="fashion/men-31225/shoes-17421/loafers-and-moccasins-23293", **SEARCH)
    assert calls[-1]["path"] == "fashion/men-31225/shoes-17421/loafers-and-moccasins-23293" and len(out["products"]) == 50
    with pytest.raises(fetch.NoonNotFound, match="category 'fashion/men-31225' not found"):
        api.category_products(category="fashion/men-31225", **SEARCH)


# ---- products -------------------------------------------------------------------------

@pytest.fixture
def product(monkeypatch):
    calls = []

    def install(name):
        def fake(country, language, sku):
            calls.append((country, language, sku))
            if name is None:
                raise fetch.NoonNotFound(f"product {sku} not found")
            return load(name)
        monkeypatch.setattr(fetch, "fetch_product", fake)
        return calls
    return install


def test_details_and_offers_slice_one_record(product):
    product("product_N70211544V.json")
    details = api.product_details(sku="N70211544V", country="ae", language="en")
    assert list(details)[:5] == ["sku", "name", "link", "country", "language"]
    assert "offers" not in details and "slug" not in details
    assert details["offers_count"] == 10 and details["buy_box"]["offer_code"] == "d4224ff87ab9354d"
    offers = api.product_offers(sku="N70211544V", country="ae", language="en")
    assert offers["offers_count"] == 10 == len(offers["offers"]) and offers["currency"] == "AED"
    assert offers["lowest_price"] == 4299 and offers["offers"][0]["is_buy_box"] is True


def test_unknown_product_is_a_404(product):
    product(None)
    with pytest.raises(fetch.NoonNotFound, match="product N00000000V not found on noon"):
        api.product_details(sku="N00000000V", country="ae", language="en")


def test_a_product_the_country_does_not_sell_answers_no_offers(product):
    product("product_no_offers.json")
    offers = api.product_offers(sku="N70211544V", country="sa", language="en")
    assert offers["offers"] == [] and offers["offers_count"] == 0 and offers["lowest_price"] is None


def test_bulk_and_related(monkeypatch):
    monkeypatch.setattr(fetch, "fetch_bulk", lambda country, language, skus: load("bulk_one_unknown.json"))
    out = api.products_bulk(skus=["N70211553V", "N00000000V", "N70211669V"], country="ae", language="en")
    assert (out["requested_count"], out["found_count"], out["not_found"]) == (3, 2, ["N00000000V"])
    monkeypatch.setattr(fetch, "fetch_related", lambda country, language, sku: load("related_N70211544V.json"))
    related = api.products_related(sku="N70211544V", country="ae", language="en")
    assert related["count"] == 87 == len(related["products"])


# ---- reviews --------------------------------------------------------------------------

REVIEWS = {"sku": "N70211544V", "country": "ae", "language": "en", "page": 1, "sort": "helpful", "ratings": None,
           "with_images": None, "all_variants": None}


@pytest.fixture
def reviews(monkeypatch, product):
    product("product_N70211544V.json")
    seen = {"pages": [], "lists": 0, "summaries": 0}

    def install(page=None, page_error=None, list_answer=None, summary=None):
        def fake_page(country, language, slug, sku, **filters):
            seen["pages"].append({"country": country, "language": language, "slug": slug, "sku": sku, **filters})
            if page_error:
                raise page_error
            return load(page)

        def fake_list(country, language, sku, brand_code, **filters):
            seen["lists"] += 1
            if list_answer is None:
                raise fetch.NoonBlocked("HTTP 403 for reviews")
            return list_answer

        def fake_summary(country, language, sku, referer=None):
            seen["summaries"] += 1
            if summary is None:
                raise fetch.NoonBlocked("HTTP 403 for review summary")
            return summary
        monkeypatch.setattr(fetch, "fetch_reviews_page", fake_page)
        monkeypatch.setattr(fetch, "fetch_reviews_json", fake_list)
        monkeypatch.setattr(fetch, "fetch_review_summary", fake_summary)
        return seen
    return install


def test_reviews_come_from_the_products_own_page(reviews):
    seen = reviews(page="reviews_page_1.html", summary=load("review_summary.json"))
    out = api.product_reviews(**REVIEWS)
    assert seen["pages"] == [{"country": "ae", "language": "en", "sku": "N70211544V", "page": 1, "sort": "helpful",
                              "slug": "iphone-17-pro-max-256-gb-silver-5g-e-sim-only-middle-east-version",
                              "ratings": None, "with_images": False, "grouped": True}]
    assert seen["lists"] == 0 and seen["summaries"] == 1
    assert list(out)[:5] == ["sku", "name", "link", "country", "language"] and list(out)[-3:] == ["ai_summary", "reviews", "pagination"]
    assert len(out["reviews"]) == 15 and len(out["ai_summary"]) == 4
    assert out["pagination"] == {"page": 1, "items_per_page": 15, "total_pages": 282, "total_count": 4216}


def test_a_saudi_request_reads_the_uae_page(reviews):
    seen = reviews(page="reviews_page_1.html", summary=load("review_summary.json"))
    out = api.product_reviews(**{**REVIEWS, "country": "sa"})
    assert seen["pages"][0]["country"] == "ae" and out["country"] == "sa"


def test_page_two_asks_no_summary_and_a_narrowed_list_has_no_total(reviews):
    seen = reviews(page="reviews_page_one_star.html", summary=load("review_summary.json"))
    out = api.product_reviews(**{**REVIEWS, "page": 2, "sort": "low", "ratings": [1], "with_images": True, "all_variants": False})
    assert seen["summaries"] == 0 and out["ai_summary"] is None
    assert seen["pages"][0]["sort"] == "low" and seen["pages"][0]["ratings"] == [1]
    assert seen["pages"][0]["with_images"] is True and seen["pages"][0]["grouped"] is False
    assert out["pagination"]["total_count"] is None and out["pagination"]["total_pages"] == 44


def test_a_failed_summary_never_costs_the_reviews(reviews):
    reviews(page="reviews_page_1.html", summary=None)
    out = api.product_reviews(**REVIEWS)
    assert out["ai_summary"] is None and len(out["reviews"]) == 15


def test_a_failed_summary_is_not_stored_as_no_summary(reviews, monkeypatch):
    import cache
    if not hasattr(cache, "storage"):
        # only the hosted cache.py has the storage() this test swaps; the open-source kit ships a stand-in without one
        pytest.skip("needs the hosted response cache (cache.storage); this cache.py is the kit's stand-in")

    class Store:                                        # the response cache's contract: get -> {"data": ...} or None
        def __init__(self):
            self.rows = {}

        def get(self, namespace, data):
            key = (namespace, json.dumps(data, sort_keys=True))
            return {"data": self.rows[key]} if key in self.rows else None

        def put(self, namespace, data, result, ttl):
            self.rows[(namespace, json.dumps(data, sort_keys=True))] = result

    store = Store()
    monkeypatch.setattr(cache, "storage", lambda: store)
    monkeypatch.setattr(api, "cached_call", cache.cached_call)          # this test runs with the cache on
    reviews(page="reviews_page_1.html", summary=None)                   # the digest call is refused once
    assert api.product_reviews(**REVIEWS)["ai_summary"] is None
    assert not [namespace for namespace, _ in store.rows if namespace == "noon.review_summary"]
    seen = reviews(page="reviews_page_1.html", summary=load("review_summary.json"))
    out = api.product_reviews(**{**REVIEWS, "sort": "time"})            # the next reviews call of the product asks again
    assert len(out["ai_summary"]) == 4 and seen["summaries"] == 2
    assert api.product_reviews(**{**REVIEWS, "sort": "high"})["ai_summary"] == out["ai_summary"]
    assert seen["summaries"] == 2                                       # a digest that answered is served from the cache


def test_the_list_call_is_the_fallback_of_the_page(reviews):
    seen = reviews(page_error=fetch.NoonBlocked("HTTP 403 for reviews page"), list_answer=load("reviews_list_N70211544V.json"),
                   summary=load("review_summary.json"))
    out = api.product_reviews(**REVIEWS)
    assert seen["lists"] == 1 and len(out["reviews"]) == 10 and out["rating"] == 4.5


def test_when_page_and_list_both_fail_the_pages_error_is_raised(reviews):
    reviews(page_error=fetch.NoonBlocked("HTTP 403 for reviews page of N70211544V"))
    with pytest.raises(fetch.NoonBlocked, match="reviews page"):
        api.product_reviews(**REVIEWS)
    # a missing page for a product that exists is the site's failure, not a 404
    reviews(page_error=fetch.NoonNotFound("reviews page of N70211544V not found"))
    with pytest.raises(fetch.NoonUpstreamError, match="served no reviews page"):
        api.product_reviews(**REVIEWS)


def test_a_block_page_in_place_of_the_reviews_page_is_an_upstream_error(reviews):
    reviews(page="blocked_access_denied.html")
    with pytest.raises(fetch.NoonUpstreamError, match="carried no review data"):
        api.product_reviews(**REVIEWS)


def test_a_product_without_reviews_is_an_empty_page(reviews):
    seen = reviews(page="reviews_page_no_reviews.html", summary=load("review_summary.json"))
    out = api.product_reviews(**REVIEWS)
    assert out["reviews"] == [] and out["rating"] is None and out["ai_summary"] is None and seen["summaries"] == 0
    assert out["pagination"]["total_pages"] == 0


def test_reviews_of_an_unknown_product_are_a_404(reviews, product):
    reviews(page="reviews_page_1.html")
    product(None)
    with pytest.raises(fetch.NoonNotFound, match="product N00000000V not found"):
        api.product_reviews(**{**REVIEWS, "sku": "N00000000V"})


# ---- categories, brands, sellers, suggestions -----------------------------------------

def test_departments_come_with_one_level_of_children(listing):
    calls = listing(load("listing_deals_all.json"))
    out = api.categories_list(category=None, country="ae", language="en")
    assert calls[0]["path"] == "deals-all" and out["count"] == 16
    fashion = next(node for node in out["categories"] if node["path"] == "fashion")
    assert fashion["subcategories_count"] > 500 and fashion["children"] and fashion["children"][0]["children"] == []
    assert fashion["children"][0]["subcategories_count"] > 0


def test_a_category_comes_with_everything_under_it(listing):
    calls = listing(load("category_electronics.json"))
    out = api.categories_list(category="electronics-and-mobiles/mobiles-and-accessories", country="ae", language="en")
    assert calls[0]["path"] == "electronics-and-mobiles/mobiles-and-accessories" and out["count"] == 1
    node = out["categories"][0]
    assert node["name"] == "Mobiles & Accessories" and node["parent_id"] == 10168
    assert node["children"][0]["children"][0]["name"] == "Cases & Covers"
    with pytest.raises(fetch.NoonNotFound, match="category 'fashion' not found"):
        api.categories_list(category="fashion", country="ae", language="en")       # not in this answer's tree


def test_a_category_whose_code_carries_capitals_or_spaces_is_found(listing):
    listing(load("listing_deals_all.json"))
    for path, name in (("books/childrens-books/adventure-YFC", "Children's Adventure Books"),
                       ("grocery-store/Herbs & Spices", "Herbs & Spices"),
                       ("Grocery-Store/herbs & spices", "Herbs & Spices")):
        node = api.categories_list(category=path, country="ae", language="en")["categories"][0]
        assert node["name"] == name
    assert node["path"] == "grocery-store/Herbs & Spices"                          # the site's own code
    assert node["link"] == "https://www.noon.com/uae-en/grocery-store/Herbs%20&%20Spices/"


def test_brands_list(monkeypatch):
    seen = {}

    def fake(country, language, page=1, limit=50, search=None):
        seen.update(page=page, limit=limit, search=search)
        return load("brands_search_sam.json")
    monkeypatch.setattr(fetch, "fetch_brands", fake)
    out = api.brands_list(query="sam", country="ae", language="en", page=2)
    assert seen == {"page": 2, "limit": 100, "search": "sam"} and len(out["brands"]) == 100
    assert out["pagination"] == {"page": 2, "items_per_page": 100, "has_next": True, "total_pages": None, "total_count": None}
    monkeypatch.setattr(fetch, "fetch_brands", lambda *a, **k: load("brands_past_end.json"))
    assert api.brands_list(query=None, country="ae", language="en", page=999)["pagination"]["has_next"] is False


def test_seller_details_and_the_unknown_seller(monkeypatch):
    monkeypatch.setattr(fetch, "fetch_seller_profile", lambda country, language, seller: load("seller_p_11365.json"))
    out = api.seller_details(seller="p-11365", country="ae", language="en")
    assert out["name"] == "NAH eStore LLC" and out["country"] == "ae"
    monkeypatch.setattr(fetch, "fetch_seller_profile", lambda country, language, seller: load("seller_unknown.json"))
    with pytest.raises(fetch.NoonNotFound, match="seller p-999999999 not found"):
        api.seller_details(seller="p-999999999", country="ae", language="en")


def test_seller_reviews(monkeypatch):
    seen = {}

    def fake(country, language, seller, **kw):
        seen.update(kw)
        return load("seller_reviews_p_11365.json")
    monkeypatch.setattr(fetch, "fetch_seller_reviews", fake)
    out = api.seller_reviews(seller="p-11365", country="ae", language="en", page=1, per_page=10, sort="low", ratings=[1, 2],
                             review_language=None)
    assert seen == {"page": 1, "per_page": 10, "sort": "low", "ratings": [2, 1], "lang": "xx"}
    assert len(out["reviews"]) == 10 and out["pagination"]["total_count"] == 23 and list(out)[-2:] == ["reviews", "pagination"]
    out = api.seller_reviews(seller="p-11365", country="ae", language="en", page=1, per_page=10, sort="time", ratings=None,
                             review_language="ar")
    assert seen["lang"] == "ar" and out["pagination"]["total_count"] is None


def test_seller_reviews_of_an_unknown_seller_are_a_404(monkeypatch):
    monkeypatch.setattr(fetch, "fetch_seller_reviews", lambda *a, **k: load("seller_reviews_unknown.json"))
    monkeypatch.setattr(fetch, "fetch_seller_profile", lambda country, language, seller: None)
    with pytest.raises(fetch.NoonNotFound):
        api.seller_reviews(seller="p-999999999", country="ae", language="en", page=1, per_page=10, sort="time",
                           ratings=None, review_language=None)
    # a page past the end of a seller that exists is an empty page
    monkeypatch.setattr(fetch, "fetch_seller_reviews", lambda *a, **k: load("seller_reviews_past_end.json"))
    out = api.seller_reviews(seller="p-9404", country="ae", language="en", page=999999, per_page=10, sort="time",
                             ratings=None, review_language=None)
    assert out["reviews"] == [] and out["pagination"]["total_pages"] > 13000


def test_suggestions(monkeypatch):
    monkeypatch.setattr(fetch, "fetch_suggestions", lambda country, language, query: load("suggestions_iphone.json"))
    out = api.search_suggestions(query="iphone", country="ae", language="en")
    assert out["count"] == 10 and out["suggestions"][0]["query"] == "iphone 18 pro max 256"
