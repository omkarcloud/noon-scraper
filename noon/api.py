"""The /noon/* endpoint functions (route_glue's route_table calls them with
the schema's loaded kwargs).

Result pages (search, a category, a brand, a seller) are one catalog call
each: the endpoint picks the path and writes the filters the way the site's
own links do. Product details, offers and the reviews page's slug slice ONE
cached product record (api._record), so a client asking all three for the
same product pays one product call. Reviews come from the site's own reviews
page; the list call it replaced is tried once when the page fails.
"""
from cache import cached_call
from noon import cache_config as ttl
from noon import fetch, parsers, refs
from noon.fetch import NoonBadRequest, NoonNotFound, NoonUpstreamError
from scraper_utils import tanstack

BRANDS_PAGE_SIZE = 100       # the directory and the brand search both answered 100 a page (2026-12-02)
DEPARTMENTS_LISTING = "deals-all"     # the listing whose category facet holds every department (16 on 2026-12-02)
# The reviews of a product are the same in every country, and Saudi Arabia's
# pages answer 403 over plain HTTP: a Saudi request reads the UAE page.
REVIEWS_PAGE_COUNTRY = {"sa": "ae"}


def _market(country, language):
    return {"country": country, "language": language, "currency": refs.currency(country)}


def _number(value):
    """A price bound as the site's links write it: 100, not 100.0."""
    return int(value) if float(value).is_integer() else value


# ---- result pages --------------------------------------------------------------------

def _filter_pairs(query=None, sort=None, brand=None, seller=None, min_price=None, max_price=None, min_rating=None,
                  fulfillment=None, delivery=None, deal=None, price_drop=None, new_arrivals=None, filters=None):
    """The query of a catalog call, in the site's own form, and the facet
    codes it must echo back for the call to count as filtered."""
    pairs, asked = [], []
    if query:
        pairs.append(("q", query))
    for code in brand or []:
        pairs.append(("f[brand][]", code))
    if seller:
        pairs.append(("f[partner][]", refs.seller_filter(seller)))
    if min_price is not None:
        pairs.append(("f[price][min]", _number(min_price)))
    if max_price is not None:
        pairs.append(("f[price][max]", _number(max_price)))
    if min_rating is not None:
        pairs.append(("f[product_rating][min]", _number(min_rating)))
    for code, token in (("fulfillment", fulfillment), ("delivery_date", delivery), ("deal_tag", deal),
                        ("min_offer_price", price_drop), ("new_arrivals", new_arrivals)):
        if token:
            pairs.append((f"f[{code}][]", token))
    for code, option in filters or []:
        pairs.append((f"f[{code}][]", option))
        if code not in asked:
            asked.append(code)
    if sort and sort != "recommended":
        by, direction = refs.SORTS[sort]
        pairs += [("sort[by]", by), ("sort[dir]", direction)]
    return pairs, asked


def _listing(country, language, path, page, category=None, brand_page=None, seller_page=None, **filter_params):
    """One result page of a catalog path -> the parsed page.

    The site answers a path it half knows without the part it does not (an
    unknown category under a search text is answered as the plain search), and
    drops a filter code the listing does not have. Both would hand the caller
    an answer to another question, so the answer's own echo is checked: a
    category, brand page or seller page it does not name is a 404, a filter
    code it does not name a 400."""
    pairs, asked = _filter_pairs(**filter_params)
    where = refs.COUNTRIES[country]["name"]
    missing = (f"category '{category}'" if category else f"brand '{brand_page}'" if brand_page
               else f"seller {seller_page}" if seller_page else "listing")
    try:
        payload = fetch.fetch_listing(country, language, path, pairs, page)
    except NoonNotFound:
        raise NoonNotFound(f"{missing} not found on noon ({where}).")
    echo = parsers.listing_echo(payload)
    for asked_for, named, label in ((category, echo["categories"], f"category '{category}'"),
                                    (brand_page, echo["brands"], f"brand '{brand_page}'"),
                                    (seller_page, echo["sellers"], f"seller {seller_page}")):
        # a category code may carry capitals (…/loafers-and-Moccasins-23293): the case is not what tells two apart
        if asked_for and asked_for.lower() not in [name.lower() for name in named]:
            raise NoonNotFound(f"{label} not found on noon ({where}).")
    unknown = [code for code in asked if code not in echo["filters"]]
    if unknown:
        raise NoonBadRequest(f"filters: this listing has no filter '{unknown[0]}'. "
                             "The codes it offers are in its answer under `filters`.")
    return parsers.parse_listing(payload, country, language, page)


def _products_search(query, country, language, page, category=None, **filter_params):
    page_data = _listing(country, language, category or "search", page, category=category, query=query, **filter_params)
    return {"query": query, "category": category, **_market(country, language), **page_data}


def products_search(**data):
    return cached_call("noon.products_search", data, _products_search, ttl.LISTING_CACHE)


def _category_products(category, country, language, page, query=None, **filter_params):
    page_data = _listing(country, language, category, page, category=category, query=query, **filter_params)
    return {"category": category, "query": query, **_market(country, language), **page_data}


def category_products(**data):
    return cached_call("noon.category_products", data, _category_products, ttl.LISTING_CACHE)


def _brand_products(brand, country, language, page, category=None, query=None, **filter_params):
    path = f"{category}/{brand}" if category else brand
    page_data = _listing(country, language, path, page, category=category, brand_page=brand, query=query, **filter_params)
    return {"brand": brand, "category": category, "query": query, **_market(country, language), **page_data}


def brand_products(**data):
    return cached_call("noon.brand_products", data, _brand_products, ttl.LISTING_CACHE)


def _seller_products(seller, country, language, page, category=None, query=None, **filter_params):
    path = f"{seller}/{category}" if category else seller
    page_data = _listing(country, language, path, page, category=category, seller_page=seller, query=query, **filter_params)
    return {"seller": seller, "category": category, "query": query, **_market(country, language), **page_data}


def seller_products(**data):
    return cached_call("noon.seller_products", data, _seller_products, ttl.LISTING_CACHE)


# ---- the shared product record -------------------------------------------------------

def _product_record(sku, country, language):
    try:
        payload = fetch.fetch_product(country, language, sku)
    except NoonNotFound:
        raise NoonNotFound(f"product {sku} not found on noon.")
    return parsers.parse_product(payload, country, language)


def _record(sku, country, language):
    return cached_call("noon.product", {"sku": sku, "country": country, "language": language},
                       _product_record, ttl.PRODUCT_CACHE)


def product_details(sku, country, language):
    """Everything the product page shows except the full list of sellers'
    offers (products/offers): the buy-box offer is here in full, the rest as
    counts and a price range."""
    record = dict(_record(sku, country, language))
    record.pop("offers", None)
    record.pop("slug", None)
    return {**{key: record[key] for key in ("sku", "name", "link")}, "country": country, "language": language,
            **{key: value for key, value in record.items() if key not in ("sku", "name", "link")}}


def product_offers(sku, country, language):
    """Every seller's offer on a product, the buy-box one marked. A product
    the country does not sell answers no offers."""
    record = _record(sku, country, language)
    return {
        "sku": record["sku"],
        "name": record["name"],
        "link": record["link"],
        **_market(country, language),
        "offers_count": record["offers_count"],
        "lowest_price": record["lowest_price"],
        "highest_price": record["highest_price"],
        "variants": record["variants"],
        "offers": record["offers"],
    }


# ---- products/bulk and products/related ----------------------------------------------

def _products_bulk(skus, country, language):
    payload = fetch.fetch_bulk(country, language, skus)
    found = parsers.parse_bulk(payload, skus, country, language)
    return {**_market(country, language), "requested_count": len(skus), "found_count": len(found["products"]), **found}


def products_bulk(**data):
    return cached_call("noon.products_bulk", data, _products_bulk, ttl.BULK_CACHE)


def _products_related(sku, country, language):
    products = parsers.parse_related(fetch.fetch_related(country, language, sku), sku, country, language)
    return {"sku": sku, **_market(country, language), "count": len(products), "products": products}


def products_related(**data):
    return cached_call("noon.products_related", data, _products_related, ttl.LISTING_CACHE)


# ---- products/reviews ----------------------------------------------------------------

def _review_summary(sku, country, language):
    return parsers.parse_review_summary(fetch.fetch_review_summary(country, language, sku))


def _reviews_from_page(record, country, language, page, filters):
    """The reviews page of the product -> the site's review list object."""
    page_country = REVIEWS_PAGE_COUNTRY.get(country, country)
    html = fetch.fetch_reviews_page(page_country, language, record["slug"], record["sku"], page=page, **filters)
    data = parsers.reviews_page_data(tanstack.loader_data(html))
    if data is None:
        raise NoonUpstreamError(f"the reviews page of {record['sku']} carried no review data")
    return data["reviewList"]


def _product_reviews(sku, country, language, page, sort, ratings, with_images, all_variants):
    record = _record(sku, country, language)
    filters = {"sort": sort or "helpful", "ratings": ratings, "with_images": bool(with_images),
               "grouped": all_variants is not False}
    try:
        if not record.get("slug"):
            raise NoonUpstreamError(f"product {sku} has no page link to read reviews from")
        review_list = _reviews_from_page(record, country, language, page, filters)
    except (NoonUpstreamError, NoonNotFound) as page_error:
        try:
            review_list = fetch.fetch_reviews_json(country, language, record["sku"], record.get("brand_code"),
                                                   page=page, **filters)
        except (NoonUpstreamError, NoonNotFound, NoonBadRequest):
            if isinstance(page_error, NoonNotFound):
                # the product exists (its record was read), so a missing reviews page is the site's failure, not a 404
                raise NoonUpstreamError(f"the site served no reviews page for product {sku}")
            raise page_error
    exact = not with_images and all_variants is not False
    parsed = parsers.parse_reviews(review_list, page, exact_total=exact)
    summary = None
    if page == 1 and parsed["reviews"]:
        try:
            summary = cached_call("noon.review_summary", {"sku": record["sku"], "country": country, "language": language},
                                  _review_summary, ttl.REVIEW_SUMMARY_CACHE)
        except (NoonUpstreamError, NoonNotFound, NoonBadRequest):
            # the digest is an extra: its failure never costs the caller the reviews. It is caught out here,
            # past the cache, so a refused call is asked again next time instead of being stored as "no digest".
            summary = None
    reviews = parsed.pop("reviews")
    pagination = parsed.pop("pagination")
    return {"sku": record["sku"], "name": record["name"], "link": record["link"], "country": country,
            "language": language, **parsed, "ai_summary": summary, "reviews": reviews, "pagination": pagination}


def product_reviews(**data):
    return cached_call("noon.product_reviews", data, _product_reviews, ttl.REVIEWS_CACHE)


# ---- categories/list -----------------------------------------------------------------

def _find(nodes, path):
    for node in nodes:
        if (node["path"] or "").lower() == path.lower():
            return node
        found = _find(node["children"], path)
        if found:
            return found
    return None


def _count(node):
    return sum(1 + _count(child) for child in node["children"])


def _trimmed(node, depth):
    """A node with `depth` levels of children below it; deeper ones as a count."""
    return {**{key: node[key] for key in ("name", "path", "link", "id", "parent_id")},
            "subcategories_count": _count(node),
            "children": [_trimmed(child, depth - 1) for child in node["children"]] if depth > 0 else []}


def _full(node):
    return {**{key: node[key] for key in ("name", "path", "link", "id", "parent_id")},
            "subcategories_count": _count(node), "children": [_full(child) for child in node["children"]]}


def _categories_list(category, country, language):
    """Without `category`: the departments with their direct subcategories.
    With one: that category with everything under it."""
    path = category or DEPARTMENTS_LISTING
    try:
        payload = fetch.fetch_listing(country, language, path, [], 1)
    except NoonNotFound:
        raise NoonNotFound(f"category '{category}' not found on noon ({refs.COUNTRIES[country]['name']}).")
    tree = parsers.parse_category_tree(payload, country, language)
    if not category:
        categories = [_trimmed(node, 1) for node in tree]
    else:
        node = _find(tree, category)
        if node is None:
            raise NoonNotFound(f"category '{category}' not found on noon ({refs.COUNTRIES[country]['name']}).")
        categories = [_full(node)]
    return {"category": category, "country": country, "language": language, "count": len(categories),
            "categories": categories}


def categories_list(**data):
    return cached_call("noon.categories_list", data, _categories_list, ttl.CATEGORIES_CACHE)


# ---- brands/list ---------------------------------------------------------------------

def _brands_list(query, country, language, page):
    payload = fetch.fetch_brands(country, language, page=page, limit=BRANDS_PAGE_SIZE, search=query)
    brands, popular, last = parsers.parse_brands(payload, country, language)
    return {
        "query": query, "country": country, "language": language,
        "popular_brands": popular,
        "brands": brands,
        "pagination": {"page": page, "items_per_page": BRANDS_PAGE_SIZE, "has_next": not last,
                       "total_pages": None, "total_count": None},
    }


def brands_list(**data):
    return cached_call("noon.brands_list", data, _brands_list, ttl.BRANDS_CACHE)


# ---- sellers -------------------------------------------------------------------------

def _seller_details(seller, country, language):
    payload = fetch.fetch_seller_profile(country, language, seller)
    if not isinstance(payload, dict) or not payload.get("sellerName"):
        raise NoonNotFound(f"seller {seller} not found on noon.")
    return {**parsers.parse_seller(payload, seller, country, language), "country": country, "language": language}


def seller_details(**data):
    return cached_call("noon.seller_details", data, _seller_details, ttl.SELLER_CACHE)


def _seller_reviews(seller, country, language, page, per_page, sort, ratings, review_language):
    payload = fetch.fetch_seller_reviews(country, language, seller, page=page, per_page=per_page, sort=sort or "time",
                                         ratings=sorted(ratings, reverse=True) if ratings else None,
                                         lang=review_language or "xx")
    if payload.get("summary") is None and not payload.get("list") and page == 1 and not ratings and not review_language:
        # the call answers an empty list for a seller it does not know and for one without reviews:
        # the profile call tells them apart
        seller_details(seller=seller, country=country, language=language)
    parsed = parsers.parse_seller_reviews(payload, page, per_page, exact_total=not review_language)
    reviews = parsed.pop("reviews")
    pagination = parsed.pop("pagination")
    return {"seller": seller, "link": refs.seller_link(country, language, seller), "country": country,
            "language": language, **parsed, "reviews": reviews, "pagination": pagination}


def seller_reviews(**data):
    return cached_call("noon.seller_reviews", data, _seller_reviews, ttl.SELLER_REVIEWS_CACHE)


# ---- search/suggestions --------------------------------------------------------------

def _search_suggestions(query, country, language):
    suggestions = parsers.parse_suggestions(fetch.fetch_suggestions(country, language, query))
    return {"query": query, "country": country, "language": language, "count": len(suggestions),
            "suggestions": suggestions}


def search_suggestions(**data):
    return cached_call("noon.search_suggestions", data, _search_suggestions, ttl.SUGGESTIONS_CACHE)
