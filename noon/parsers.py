"""Raw noon answers -> clean dicts for every /noon/* endpoint. Pure functions, no I/O.

Fixtures (noon/fixtures/, raw answers as the site sent them through a UAE
exit; `.gz` = the same answer packed):
  captured 2026-11-28
    search_iphone.json.gz, search_iphone_egypt_arabic.json.gz, category_electronics.json.gz,
    brand_in_category.json.gz, seller_products_page_2.json, not_found.json,
    product_N70211544V.json.gz, product_fashion_sizes.json, product_sparse.json,
    product_no_offers.json, product_egypt.json.gz, bulk_two.json, bulk_one_unknown.json,
    reviews_list_N70211544V.json, reviews_list_none.json, review_summary.json,
    seller_p_11365.json, seller_p_9404.json, seller_unknown.json, seller_reviews_p_11365.json,
    seller_reviews_unknown.json, suggestions_none.json, brands_page_1.json, brands_search_sam.json,
    brands_search_none.json, brands_past_end.json
  captured 2026-12-02
    search_no_rows.json, listing_deals_all.json.gz, product_book.json, product_grocery.json,
    product_global_store.json.gz, related_N70211544V.json.gz, reviews_page_1.html.gz,
    reviews_page_past_end.html.gz, reviews_page_no_reviews.html.gz, reviews_page_one_star.html.gz,
    seller_reviews_past_end.json, suggestions_iphone.json, blocked_access_denied.html

What the site's answers look like:
  * a result page: {hits, nbHits, nbPages, facets, search (the echo of what
    the site understood), breadcrumbs, ...}. Sponsored rows sit among the
    hits with is_ad; they are returned apart.
  * prices are whole currency units with decimals (3099, 91615.05); `price`
    is the list price and `sale_price` the price asked now (null when there
    is no discount). No answer names its currency: it follows the country.
  * texts for display carry tags (<b>, <a>, <divider>) and the site's own
    glyphs for the dirham and the riyal; both are cleaned here.
  * dates come four ways: 2026-03-12, 2025-07-10T23:20:35Z,
    "12-17-2026, 17:00:00" (month first) and "March, 2018".
"""
import re

from noon import refs
from scraper_utils.dates import iso_day, iso_utc
from scraper_utils.text import clean, html_to_text, multiline, plain
from scraper_utils.values import amount, as_dict, as_list, bool_or_none, count, first_float, first_int, g, number, rating

PAGE_SIZE = 50
REVIEWS_PAGE_SIZE = 15

_GLYPH_RE = re.compile("[" + "".join(refs.CURRENCY_GLYPHS) + "]")
_MONTHS = {name: index for index, name in enumerate(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"), 1)}
_US_DATE_RE = re.compile(r"^\s*(\d{1,2})-(\d{1,2})-(\d{4})(?:,\s*(\d{2}):(\d{2}):(\d{2}))?")
_DIVIDER_RE = re.compile(r"\s*<divider>.*?</divider>\s*", re.S)
_TAG_RE = re.compile(r"<[a-zA-Z/][^>]*>")


# ---- values --------------------------------------------------------------------------

def text(value):
    """A display text as plain text: tags and entities out, the site's
    currency glyphs written as the currency's code, whitespace collapsed."""
    if not isinstance(value, str):
        return None
    value = _GLYPH_RE.sub(lambda m: refs.CURRENCY_GLYPHS[m.group(0)], value)
    return plain(value)


def long_text(value):
    """A description: HTML to readable lines, plain text kept with its line breaks."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = _GLYPH_RE.sub(lambda m: refs.CURRENCY_GLYPHS[m.group(0)], value)
    return html_to_text(value) if _TAG_RE.search(value) else multiline(value)


def month_first_date(value):
    """'12-17-2026, 17:00:00' (the site's month-first form) -> '2026-12-17'."""
    match = _US_DATE_RE.match(value) if isinstance(value, str) else None
    if not match:
        return None
    month, day, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def year_month(value):
    """'March, 2018' -> '2018-03'; anything else -> None."""
    match = re.match(r"^\s*([A-Za-z]+),?\s+(\d{4})\s*$", value) if isinstance(value, str) else None
    month = _MONTHS.get(match.group(1).lower()) if match else None
    return f"{match.group(2)}-{month:02d}" if month else None


def rank(value):
    """'#31' -> 31."""
    return first_int(value) if isinstance(value, str) else (value if isinstance(value, int) else None)


def discount_percent(price, sale_price):
    price, sale_price = number(price), number(sale_price)
    if not price or sale_price is None or sale_price >= price:
        return None
    return int(round((price - sale_price) * 100 / price))


def pricing(price, sale_price, country):
    """The site's pair (list price, price asked now or null) -> the price a
    buyer pays, the price before the discount (null without one), the
    discount in percent and the country's currency."""
    list_price, asked = amount(price), amount(sale_price)
    discounted = asked is not None and list_price is not None and asked < list_price
    return {
        "price": asked if asked is not None else list_price,
        "original_price": list_price if discounted else None,
        "discount_percent": discount_percent(list_price, asked) if discounted else None,
        "currency": refs.currency(country) if (list_price is not None or asked is not None) else None,
    }


def highlights(value):
    """'256GB <divider> | </divider> 3692mAh' -> ['256GB', '3692mAh']."""
    if not isinstance(value, str) or not value.strip():
        return []
    return [part for part in (text(piece) for piece in _DIVIDER_RE.split(value)) if part]


def _images(keys, links=None):
    out = []
    for item in as_list(links) or as_list(keys):
        link = refs.image_link(item)
        if link and link not in out:
            out.append(link)
    return out


def _flags(row):
    flags = [flag for flag in as_list(row.get("flags")) if isinstance(flag, str)]
    return flags


def _fulfillment(flags):
    """What the row's flags say about who ships it."""
    return {
        "is_express": "fbn" in flags,                 # shipped by noon ("express")
        "is_supermall": "rocket" in flags,            # the fast-delivery store
        "is_global": "global" in flags,               # shipped from abroad
        "is_marketplace": "marketplace" in flags,     # shipped by the seller
        "is_free_delivery_eligible": "free_delivery_eligible" in flags,
    }


def _coupon(row, country, language, of_offer=False):
    """The coupon a row or an offer advertises (the discount_* keys). Only
    an offer's coupons say whether the site applies them by itself."""
    code = clean(row.get("discount_tag_code"))
    title = text(row.get("discount_tag_title"))
    if not code and not title:
        return None
    coupon = {
        "code": code,
        "title": title,
        "detail": text(row.get("discount_tag_detail")),
        "terms": [t for t in (text(term) for term in as_list(row.get("discount_tag_terms"))) if t],
    }
    if of_offer:
        coupon["is_auto_applied"] = bool(row.get("discount_tag_autoapplied"))
    coupon["link"] = _site_link(row.get("discount_canonical_url"), country, language)
    return coupon


def _site_link(path, country, language):
    """A path the site writes without its storefront ('/bank-offers-ae') -> the page's link in the storefront."""
    if not isinstance(path, str) or not path.strip():
        return None
    if path.startswith(("http://", "https://")):
        return path
    return refs.page_link(country, language, path.split("?")[0])


def _seller_rating(block):
    """partner_ratings_sellerlab -> the seller's public figures."""
    block = as_dict(block)
    metrics = {m.get("metric"): m.get("value") for m in as_list(block.get("metrics")) if isinstance(m, dict)}
    return {
        "rating": rating(block.get("partner_rating")),
        "ratings_count": count(block.get("num_of_rating")) if block.get("num_of_rating") is not None else None,
        "positive_ratings_percent": number(block.get("positive_seller_rating")),
        "as_described_percent": number(block.get("as_described_rate")),
        "partner_since_years": number(metrics.get("partner_since")),
        "is_official": bool_or_none(block.get("is_official")),
        "badges": [t for t in (text(b.get("title")) for b in as_list(block.get("badges")) if isinstance(b, dict)) if t],
    }


def _nudges(row):
    return [t for t in (text(n.get("text")) for n in as_list(row.get("nudges")) if isinstance(n, dict)) if t]


# ---- a product row (result pages, bulk, related) -------------------------------------

def parse_product_row(hit, country, language):
    """One hit of a result page -> a product row."""
    flags = _flags(hit)
    seller = _seller_rating(hit.get("partner_ratings_sellerlab"))
    supermall = as_dict(hit.get("rocket"))
    sku = clean(hit.get("sku")) or clean(hit.get("sku_config"))
    offer_code = clean(hit.get("offer_code"))
    return {
        "sku": sku,
        "name": clean(hit.get("name")),
        "link": refs.product_link(country, language, clean(hit.get("url")), sku, offer_code),
        "brand": clean(hit.get("brand")),
        "brand_code": clean(hit.get("brand_code")),
        "image": refs.image_link(hit.get("image_url") or hit.get("image_key")),
        "images": _images(hit.get("image_keys"), hit.get("image_urls")),
        "video": clean(g(hit, "video_config", "url")),
        **pricing(hit.get("price"), hit.get("sale_price"), country),
        "rating": rating(g(hit, "product_rating", "value")),
        "ratings_count": count(g(hit, "product_rating", "count")) if g(hit, "product_rating", "count") is not None else None,
        "is_buyable": bool_or_none(hit.get("is_buyable")),
        "stock": number(hit.get("stock")),
        "low_stock_left": number(hit.get("low_stock_nudge_value")),
        "minimum_quantity": number(hit.get("stock_minimum_quantity")),
        "is_bestseller": bool_or_none(hit.get("is_bestseller")),
        "best_seller_rank": rank(hit.get("best_seller_rank")),
        "deal": text(g(hit, "deal_tag", "text")),
        "badges": _nudges(hit),
        "highlights": highlights(hit.get("key_highlights")),
        "specifications": [{"name": clean(name), "value": clean(str(value))}
                           for name, value in as_dict(hit.get("plp_specifications")).items() if clean(name)],
        "delivery_estimate": text(hit.get("estimated_delivery_date")),
        **_fulfillment(flags),
        "is_pickup_eligible": bool_or_none(hit.get("is_collection_eligible")),
        "is_freebie": bool_or_none(hit.get("is_freebie")),
        "has_3d_view": bool_or_none(hit.get("show_3d")),
        "seller": {
            "name": clean(hit.get("store_name")),
            "logo": clean(g(hit, "assets", "logo")),
            "rating": seller["rating"],
            "ratings_count": seller["ratings_count"],
            "positive_ratings_percent": seller["positive_ratings_percent"],
        },
        "coupon": _coupon(hit, country, language),
        "coupons_count": number(hit.get("discount_tag_count")),
        "supermall_offer": {
            "offer_code": clean(supermall.get("offer_code")),
            **pricing(supermall.get("price"), supermall.get("sale_price"), country),
            "delivery_estimate": text(supermall.get("estimation_text")),
        } if supermall else None,
        "category_id": number(g(hit, "wishlist_data", "cat_id")),
        "catalog_sku": clean(hit.get("catalog_sku")),
        "offer_code": offer_code,
        "flags": flags,
    }


def _rows(payload, country, language):
    organic, sponsored = [], []
    for hit in as_list(as_dict(payload).get("hits")):
        if not isinstance(hit, dict):
            continue
        (sponsored if hit.get("is_ad") else organic).append(parse_product_row(hit, country, language))
    return organic, sponsored


# ---- filters (the facets of a result page) -------------------------------------------

def _category_node(node, country, language):
    code = clean(node.get("code"))
    return {
        "name": clean(node.get("name")),
        "path": code,
        "link": refs.category_link(country, language, code),
        "id": number(node.get("id_category")),
        "parent_id": number(node.get("id_category_parent")),
        "children": [_category_node(child, country, language)
                     for child in as_list(node.get("children")) if isinstance(child, dict)],
    }


def parse_category_tree(payload, country, language):
    """The category facet of a result page -> the tree of categories its rows
    are in: [{name, path, link, id, parent_id, children}]. [] without one."""
    for facet in as_list(as_dict(payload).get("facets")):
        if isinstance(facet, dict) and facet.get("code") == "category":
            return [_category_node(node, country, language)
                    for node in as_list(facet.get("data")) if isinstance(node, dict)]
    return []


def parse_filters(payload):
    """The facets of a result page -> the filters it offers. A list filter
    names its options ({code, name, description}); `price` gives its range.
    The category tree is left to parse_category_tree; the rating facet is a
    range the caller sets with min_rating."""
    out = []
    for facet in as_list(as_dict(payload).get("facets")):
        if not isinstance(facet, dict) or facet.get("code") in ("category", None):
            continue
        code, data = clean(facet.get("code")), facet.get("data")
        entry = {"code": code, "name": clean(facet.get("name")), "type": clean(facet.get("type")),
                 "param": _filter_param(code), "min": None, "max": None, "options": []}
        if isinstance(data, list):
            for option in data:
                if isinstance(option, dict) and option.get("code") is not None:
                    entry["options"].append({
                        "code": _option_value(code, clean(str(option.get("code")))),
                        "name": clean(option.get("name")),
                        "description": text(option.get("title")) or None,
                    })
        elif isinstance(data, dict):
            if code == "price":
                entry["min"], entry["max"] = amount(data.get("min")), amount(data.get("max"))
            else:                                   # the rating facet: {"4.5": 0, ...}
                marks = sorted(mark for mark in (number(key) for key in data) if mark is not None)
                if marks:
                    entry["min"], entry["max"] = marks[0], marks[-1]
        out.append(entry)
    return out


def _option_value(code, token):
    """A facet option as the request param takes it: the fixed filters have
    public words (rocket -> supermall, ndd -> tomorrow), a seller is p-<id>."""
    if code == "fulfillment":
        return refs._public(refs.FULFILLMENT, token)
    if code == "delivery_date":
        return refs._public(refs.DELIVERY, token)
    if code == "partner":
        return refs.seller_from_code(token) or token
    return token


def _filter_param(code):
    """The request param that sets a facet: its own param, or `filters`."""
    named = refs.NAMED_FACETS.get(code)
    return named if named else "filters"


def listing_echo(payload):
    """What the site says it understood of a result-page call (its `search`
    object): the category paths, the brand codes and the sellers the path
    named, and the facet codes it applied."""
    echo = as_dict(as_dict(payload).get("search"))
    return {
        "categories": [str(code).strip("/") for code in as_list(echo.get("category"))],
        "brands": [str(code) for code in as_list(echo.get("brand"))],
        "sellers": [refs.seller_from_code(code) or str(code) for code in as_list(echo.get("partners"))],
        "filters": set(as_dict(echo.get("f"))),
    }


# ---- a result page -------------------------------------------------------------------

def parse_listing(payload, country, language, page=1):
    """A result page (search, category, brand, seller, deal listing) -> rows,
    sponsored rows, the filters on offer and the paging block. A page past
    the site's last one is an empty page (the site repeats its last page or
    answers no rows, depending on the listing)."""
    payload = as_dict(payload)
    total_pages = number(payload.get("nbPages")) or 0
    total_count = number(payload.get("nbHits"))
    organic, sponsored = _rows(payload, country, language)
    if page > max(total_pages, 1):
        organic, sponsored = [], []
    echo = as_dict(payload.get("search"))
    sort = as_dict(echo.get("sort"))
    crumbs = [{"name": clean(crumb.get("name")), "path": clean(crumb.get("code")),
               "link": refs.category_link(country, language, crumb.get("code"))}
              for crumb in as_list(payload.get("breadcrumbs"))
              if isinstance(crumb, dict) and clean(crumb.get("code"))]
    return {
        "title": clean(g(payload, "meta", "h1")),
        "sort": refs._SORT_NAMES.get((sort.get("by"), sort.get("dir"))),
        "breadcrumbs": crumbs,
        "products": organic,
        "sponsored_products": sponsored,
        "filters": parse_filters(payload),
        "pagination": {
            "page": page,
            "items_per_page": PAGE_SIZE,
            "total_pages": total_pages,
            "total_count": total_count,
        },
    }


def parse_bulk(payload, skus, country, language):
    """The multi-SKU call -> one row per SKU the site knows, in the order
    asked, and the SKUs it left out."""
    organic, _ = _rows(payload, country, language)
    by_sku = {row["sku"]: row for row in organic}
    found = [by_sku[sku] for sku in skus if sku in by_sku]
    return {"products": found, "not_found": [sku for sku in skus if sku not in by_sku]}


def parse_related(payload, sku, country, language):
    """The related-products call -> product rows, the product asked about left out."""
    organic, _ = _rows(payload, country, language)
    return [row for row in organic if row["sku"] != sku]


# ---- one product ---------------------------------------------------------------------

def parse_offer(offer, country, language, variant=None, is_buy_box=False):
    """One seller's offer on a product."""
    flags = _flags(offer)
    seller_code = refs.seller_from_code(offer.get("partner_code"))
    seller = _seller_rating(offer.get("partner_ratings_sellerlab"))
    coupons = [c for c in (_coupon(tag, country, language, of_offer=True) for tag in as_list(offer.get("discount_tags"))
                            if isinstance(tag, dict)) if c]
    own = _coupon(offer, country, language, of_offer=True)
    if own and not coupons:
        coupons = [own]
    imports = as_dict(offer.get("global"))
    return {
        "offer_code": clean(offer.get("offer_code")),
        "sku": clean(offer.get("sku")),
        "variant": clean(variant),
        "is_buy_box": bool(is_buy_box),
        **pricing(offer.get("price"), offer.get("sale_price"), country),
        "is_buyable": bool_or_none(offer.get("is_buyable")),
        "stock": number(offer.get("stock")),
        "minimum_quantity": number(offer.get("stock_minimum_quantity")),
        "stock_warning": text(g(offer, "messages", "stockWarning", "message")),
        "seller": {
            "id": seller_code,
            "name": clean(offer.get("store_name")),
            "link": refs.seller_link(country, language, seller_code),
            "logo": clean(g(offer, "assets", "logo")),
            **seller,
        },
        "delivery": {
            "estimate": text(offer.get("estimated_delivery")),
            "estimated_date": month_first_date(offer.get("estimated_delivery_date")),
            "order_by": iso_utc(offer.get("estimated_delivery_expires")) if offer.get("estimated_delivery_expires") else None,
            "shipping_fee_note": text(offer.get("shipping_fee_message")),
            **_fulfillment(flags),
        },
        "warranty": {"code": clean(offer.get("warranty_code")), "text": clean(offer.get("warranty"))},
        "returns": {
            "is_returnable": bool_or_none(offer.get("is_returnable")),
            "code": clean(g(offer, "return_policy", "code")),
            "text": text(g(offer, "return_policy", "text")),
            "link": clean(g(offer, "return_policy", "url")),
        },
        "deal": {
            "text": text(g(offer, "deal_tag", "text")),
            "expires_at": iso_utc(offer.get("deal_expires")) if offer.get("deal_expires") else None,
            "stock_total": number(offer.get("deal_stock_gross")),
            "stock_left": number(offer.get("deal_stock_net")),
        } if (offer.get("deal_tag") or offer.get("deal_expires")) else None,
        "coupons": coupons,
        "payment_offers": [{"name": clean(item.get("name")), "text": text(item.get("message")),
                            "link": _site_link(g(item, "action", "url"), country, language)}
                           for item in as_list(g(offer, "payment_offers", "items")) if isinstance(item, dict)],
        "installments_note": text(g(offer, "bnplMaxInstallments", "valu")) or
                             next((t for t in (text(b.get("message")) for b in as_list(offer.get("bnplBanners"))
                                               if isinstance(b, dict)) if t), None),
        "import_fees": {
            "title": text(imports.get("title")),
            "price_note": text(imports.get("label")),
            "lines": [{"label": text(line.get("label")), "amount": amount(first_float(line.get("value"))),
                       "is_total": bool(line.get("is_total"))}
                      for line in as_list(imports.get("details")) if isinstance(line, dict)],
            "note": text(imports.get("disclaimer_text")),
        } if imports else None,
        "seller_note": clean(offer.get("note")),
        "price_before_note": text(offer.get("was_price_source")),
        "badges": [t for t in (clean(b.get("title")) for b in as_list(offer.get("offer_badges")) if isinstance(b, dict)) if t],
        "nudges": _nudges(offer),
        "highlights": highlights(offer.get("key_highlights")),
        "buying_info": [t for t in (text(item.get("text")) for item in as_list(g(offer, "buying_info", "list", "items"))
                                    if isinstance(item, dict)) if t],
        "is_bestseller": bool_or_none(offer.get("is_bestseller")),
        "has_extended_warranty": bool_or_none(offer.get("has_extended_warranty")),
        "flags": flags,
    }


def _mini_product(item, country, language):
    """A small product card inside a product answer (bought together, a newer model)."""
    sku = clean(item.get("sku")) or clean(item.get("sku_config")) or clean(item.get("skuConfig"))
    offer_code = clean(item.get("offer_code")) or clean(item.get("offerCode"))
    link = item.get("link")
    return {
        "sku": sku,
        "name": clean(item.get("title")),
        "brand": clean(item.get("brand")),
        "link": (refs.SITE + "/" + refs.storefront(country, language) + link) if isinstance(link, str) and link.startswith("/")
                else refs.product_link(country, language, clean(item.get("url")), sku, offer_code),
        "image": refs.image_link(item.get("image_url") or item.get("image_key") or item.get("image")),
        **pricing(item.get("price"), item.get("sale_price", item.get("salePrice")), country),
        "offer_code": offer_code,
    }


def _media(product):
    """The gallery -> image links and video links, in the page's order."""
    images, videos = [], []

    def take(item):
        if not isinstance(item, dict):
            return
        for inner in as_list(item.get("items")):          # a grid of several pictures
            take(inner)
        link = clean(item.get("url")) or refs.image_link(item.get("source"))
        kind = item.get("type")
        if not link or kind in ("grid_animation",):
            return
        if kind == "video" or link.lower().split("?")[0].endswith((".mp4", ".m3u8", ".webm")):
            if link not in videos:
                videos.append(link)
        elif link not in images:
            images.append(link)

    for item in as_list(g(product, "media_gallery", "items")):
        take(item)
    for link in _images(product.get("image_keys"), product.get("image_urls")):
        if link not in images:
            images.append(link)
    video = clean(g(product, "video_config", "url"))
    if video and video not in videos:
        videos.append(video)
    return images, videos


def parse_product(payload, country, language):
    """A product answer -> the full record: what the product is, its variants
    (sizes) each with every seller's offer, its sibling products by option,
    and the products the page shows next to it. The buy-box offer is the one
    the page shows first (product.offer_code)."""
    payload = as_dict(payload)
    product = as_dict(payload.get("product"))
    sku = clean(product.get("sku"))
    buy_box_code = clean(product.get("offer_code"))
    slug = None
    canonical = payload.get("canonical_url")
    if isinstance(canonical, str):
        parts = [part for part in canonical.split("?")[0].strip("/").split("/") if part]
        if len(parts) >= 3 and parts[-1] == "p":
            slug = parts[-3]
    variants, offers = [], []
    for variant in as_list(product.get("variants")):
        if not isinstance(variant, dict):
            continue
        name = clean(variant.get("variant"))
        rows = [parse_offer(offer, country, language, name, clean(offer.get("offer_code")) == buy_box_code)
                for offer in as_list(variant.get("offers")) if isinstance(offer, dict)]
        slug = slug or next((clean(o.get("url")) for o in as_list(variant.get("offers")) if isinstance(o, dict) and o.get("url")), None)
        prices = [row["price"] for row in rows if row["price"] is not None]
        variants.append({
            "sku": clean(variant.get("sku")),
            "name": name,
            "is_available": bool(rows),
            "offers_count": len(rows),
            "lowest_price": min(prices) if prices else None,
        })
        offers += rows
    if offers and not any(offer["is_buy_box"] for offer in offers):
        offers[0]["is_buy_box"] = True
    buy_box = next((offer for offer in offers if offer["is_buy_box"]), None)
    images, videos = _media(product)
    best = as_dict(g(product, "best_seller", "best_seller_explore_cta"))
    newer = as_dict(g(product, "newer_model_banner", "product"))
    prices = [offer["price"] for offer in offers if offer["price"] is not None]
    overview = [long_text(block.get("content")) for block in as_list(product.get("product_overview")) if isinstance(block, dict)]
    record = {
        "sku": sku,
        "name": clean(product.get("product_title")),
        "link": refs.product_link(country, language, slug, sku),
        "slug": slug,
        "brand": clean(product.get("brand")),
        "brand_code": clean(product.get("brand_code")),
        "brand_link": refs.brand_link(country, language, product.get("brand_link")) if product.get("brand_link") else None,
        "category_path": next((clean(c.get("code")) for c in reversed(as_list(product.get("breadcrumbs")))
                               if isinstance(c, dict) and clean(c.get("code"))), None) or clean(product.get("category_code")),
        "category_id": next((number(g(offer, "wishlist_data", "cat_id")) for variant in as_list(product.get("variants"))
                             if isinstance(variant, dict) for offer in as_list(variant.get("offers"))
                             if isinstance(offer, dict) and g(offer, "wishlist_data", "cat_id") is not None), None),
        "breadcrumbs": [{"name": clean(c.get("name")), "path": clean(c.get("code")),
                         "link": refs.category_link(country, language, c.get("code"))}
                        for c in as_list(product.get("breadcrumbs")) if isinstance(c, dict) and clean(c.get("code"))],
        "description": long_text(product.get("long_description")),
        "overview": "\n\n".join(part for part in overview if part) or None,
        "features": [t for t in (text(bullet) for bullet in as_list(product.get("feature_bullets"))) if t],
        "specifications": [{"name": clean(spec.get("name")), "code": clean(spec.get("code")),
                            "value": clean(str(spec.get("value"))) if spec.get("value") is not None else None}
                           for spec in as_list(product.get("specifications")) if isinstance(spec, dict)],
        "ai_overview": [{"title": clean(item.get("title")), "description": clean(item.get("description"))}
                        for item in as_list(g(product, "ai_overview", "items")) if isinstance(item, dict)],
        "images": images,
        "videos": videos,
        "content_images": [link for link in (clean(banner.get("imageUrl"))
                                             for block in as_list(product.get("rich_content")) if isinstance(block, dict)
                                             for module in as_list(block.get("modules")) if isinstance(module, dict)
                                             for banner in as_list(module.get("banners")) if isinstance(banner, dict)) if link],
        "rating": rating(g(product, "product_rating", "value")),
        "ratings_count": count(g(product, "product_rating", "count")) if g(product, "product_rating", "count") is not None else None,
        "best_seller": {
            "rank": rank(best.get("rank")),
            "category": text(best.get("category_code")),
            "link": refs.page_link(country, language, best.get("link_url")),
        } if best else None,
        "price": buy_box["price"] if buy_box else None,
        "original_price": buy_box["original_price"] if buy_box else None,
        "discount_percent": buy_box["discount_percent"] if buy_box else None,
        "currency": refs.currency(country),
        "is_available": bool(offers),
        "offers_count": len(offers),
        "lowest_price": min(prices) if prices else None,
        "highest_price": max(prices) if prices else None,
        "buy_box": buy_box,
        "variants": variants,
        "options": [{
            "name": clean(group.get("name")),
            "code": clean(group.get("code")),
            "values": [{
                "name": clean(option.get("name")),
                "sku": clean(option.get("sku")),
                "link": refs.product_link(country, language, clean(option.get("url")), clean(option.get("sku")),
                                          clean(option.get("offer_code"))),
                "is_available": bool(option.get("is_available")),
                "is_selected": clean(option.get("sku")) == sku,
            } for option in as_list(group.get("options")) if isinstance(option, dict)],
            # what each value means, where the site explains it (a phone's regional versions)
            "guide": [{
                "name": clean(kind.get("name")),
                "points": [{"name": clean(point.get("name")), "value": clean(point.get("value"))}
                           for point in as_list(kind.get("options")) if isinstance(point, dict)],
            } for kind in as_list(g(group, "version_guide", "types")) if isinstance(kind, dict)],
        } for group in as_list(product.get("groups")) if isinstance(group, dict)],
        "buying_options": [{
            "code": clean(option.get("code")),
            "offer_code": clean(option.get("offer_code")),
            **pricing(option.get("price"), option.get("sale_price"), country),
            "delivery_estimate": text(option.get("estimation_text")),
        } for option in as_list(product.get("buying_options")) if isinstance(option, dict)],
        "frequently_bought_together": [_mini_product(item, country, language)
                                       for item in as_list(product.get("fbt_offers")) if isinstance(item, dict)],
        "newer_model": _mini_product(newer, country, language) if newer else None,
        "shipping_notes": [t for t in (text(note) for kind in ("marketplace", "global")
                                       for note in as_list(g(product, "shipping_banner_details", kind))) if t],
        "is_pickup_eligible": bool_or_none(product.get("is_collection_eligible")),
        "pickup_note": text(product.get("collection_eligible_text")),
        "size_guide_code": clean(product.get("sizing_guide")),
        "fashion_department": clean(product.get("fashion_department_code")),
        "occasion": clean(product.get("occasion_code")),
        "offers": offers,
    }
    return record


# ---- reviews -------------------------------------------------------------------------

def _review(row):
    images = [link for link in (clean(link) for link in as_list(row.get("imageUrlsV2"))) if link]
    if not images:
        images = [f"https://f.nooncdn.com/review/{name}" for name in as_list(row.get("imageUrls"))
                  if isinstance(name, str) and name]
    return {
        "id": clean(row.get("uid")),
        "title": clean(row.get("title")),
        "text": multiline(row.get("comment")),
        "rating": number(row.get("rating")),
        "author": clean(row.get("displayName")),
        "date": iso_day(row.get("updatedAt")),
        "language": clean(row.get("language")),
        "is_verified_purchase": bool_or_none(row.get("isVerifiedPurchase")),
        "helpful_count": number(row.get("helpfulCount")),
        "images": images,
        "is_image_only": bool_or_none(row.get("isImageOnly")),
        "variant_sku": clean(row.get("sku")),
        "variant": [{"name": clean(part.get("title")), "code": clean(part.get("code")), "value": clean(part.get("value"))}
                    for part in as_list(row.get("productGroupVariant")) if isinstance(part, dict)],
        "title_translation": clean(row.get("titleTranslation")),
        "text_translation": multiline(row.get("commentTranslation")),
    }


def _breakdown(rows):
    out = [{"rating": number(row.get("rating")), "count": number(row.get("count")),
            "reviews_count": number(row.get("commentCount")), "percent": number(row.get("weightedRating"))}
           for row in as_list(rows) if isinstance(row, dict)]
    return sorted(out, key=lambda row: -(row["rating"] or 0))


def parse_reviews(review_list, page=1, exact_total=True):
    """The site's review list object ({list, summary, breakdown, languages,
    pagination}: the same in the reviews page's data and in the list call) ->
    reviews, the rating summary and the paging block. `exact_total` False
    leaves the total null (the site counts written reviews for the rating
    filter only, not for the picture and variant filters)."""
    review_list = as_dict(review_list)
    summary = as_dict(review_list.get("summary"))
    paging = as_dict(review_list.get("pagination"))
    per_page = number(paging.get("perPage")) or REVIEWS_PAGE_SIZE
    total_pages = number(paging.get("totalPages")) or 0
    return {
        "rating": rating(summary.get("rating")),
        "ratings_count": number(summary.get("count")),
        "reviews_count": number(summary.get("commentCount")),
        "image_only_reviews_count": number(summary.get("imageOnlyCount")),
        "breakdown": _breakdown(review_list.get("breakdown")),
        "languages": [{"language": clean(row.get("language")), "count": number(row.get("count"))}
                      for row in as_list(review_list.get("languages")) if isinstance(row, dict)],
        "reviews": [_review(row) for row in as_list(review_list.get("list")) if isinstance(row, dict)],
        "pagination": {
            "page": page,
            "items_per_page": per_page,
            "total_pages": total_pages,
            "total_count": number(summary.get("commentCount")) if exact_total and summary else (0 if not total_pages else None),
        },
    }


def reviews_page_data(loader_data):
    """The data of the customer-reviews route among a page's loader data
    ([(route id, data)], scraper_utils.tanstack.loader_data) -> that dict
    ({sku, slug, reviewList, productReviews, ...}); None when the page is
    not a reviews page (the site's not-found page, a block page)."""
    for _, data in reversed(as_list(loader_data)):
        if isinstance(data, dict) and isinstance(data.get("reviewList"), dict) and "sku" in data:
            return data
    return None


def parse_review_summary(payload):
    """The AI digest call -> its sentences; [] when the site shows none."""
    payload = as_dict(payload)
    if payload.get("showSummary") is False:
        return []
    return [t for t in (clean(line) for line in as_list(payload.get("reviewsSummary"))) if t]


# ---- sellers -------------------------------------------------------------------------

def parse_seller(payload, seller, country, language):
    """The seller profile call -> the seller's public record."""
    payload = as_dict(payload)
    ratings = as_dict(payload.get("rating"))
    metrics = [{"name": clean(m.get("title")), "code": clean(m.get("id")), "percent": number(m.get("value"))}
               for m in as_list(payload.get("partnerMetric")) if isinstance(m, dict)]
    snapshot = as_dict(payload.get("reviewsSnapshot"))
    every = as_dict(snapshot.get("xx"))                   # "xx" = every language together
    written_in = {row.get("id_seller_review") or row.get("idSellerReview"): code
                  for code, block in snapshot.items() if code != "xx"
                  for row in as_list(as_dict(block).get("reviews")) if isinstance(row, dict)}
    latest, seen = [], set()
    for language_code, block in [("xx", every)] + [item for item in snapshot.items() if item[0] != "xx"]:
        for row in as_list(as_dict(block).get("reviews")):
            if isinstance(row, dict):
                known = written_in.get(row.get("id_seller_review") or row.get("idSellerReview"))
                review = _seller_review({**row, "language": row.get("language") or known
                                         or (None if language_code == "xx" else language_code)}, timed=True)
                if review["id"] not in seen:
                    seen.add(review["id"])
                    latest.append(review)
    return {
        "id": seller,
        "name": clean(payload.get("sellerName")),
        "link": refs.seller_link(country, language, seller),
        "logo": clean(g(payload, "assets", "logo")) or refs.image_link(payload.get("imageKeyLogo")),
        "banner": clean(g(payload, "assets", "banner")) or refs.image_link(payload.get("imageKeyBanner")),
        "seller_since": year_month(payload.get("joiningDate")),
        "rating": rating(ratings.get("partnerRating")),
        "ratings_count": number(ratings.get("totalRating")),
        "positive_ratings_percent": number(ratings.get("positiveSellerRating")),
        "customers_last_90_days": clean(payload.get("uniqueCustomers")),
        "metrics": metrics,
        "badges": [t for t in (text(b.get("title") if isinstance(b, dict) else b)
                               for b in as_list(payload.get("badgesNew")) or as_list(payload.get("badges"))) if t],
        "rating_breakdown": _breakdown(ratings.get("breakdown")),
        "reviews_count": number(every.get("count")),
        "reviews_count_by_language": [{"language": code, "count": number(as_dict(block).get("count"))}
                                      for code, block in snapshot.items() if code != "xx"],
        "latest_reviews": latest,
    }


def _seller_review(row, timed=False):
    """One review of a seller. The profile's latest reviews carry the time
    they were written (`timed`) and no translation; the reviews list gives
    the day only, and the site's translation of the text."""
    stamp = row.get("updatedAt") or row.get("created_at")
    review = {
        "id": number(row.get("idSellerReview") or row.get("id_seller_review")),
        "text": multiline(row.get("comment")),
        "rating": number(row.get("rating")),
        "author": clean(row.get("displayName") or row.get("display_name")),
        "date": iso_day(stamp),
    }
    if timed:
        review["posted_at"] = iso_utc(stamp) if isinstance(stamp, str) and "T" in stamp else None
    review["language"] = clean(row.get("language"))
    if not timed:                 # only the reviews list carries the site's translation
        review["text_translation"] = multiline(row.get("commentTranslation"))
    return review


def parse_seller_reviews(payload, page=1, per_page=10, exact_total=True):
    """The seller reviews call -> reviews, the rating summary and the paging block."""
    payload = as_dict(payload)
    summary = as_dict(payload.get("summary"))
    paging = as_dict(payload.get("pagination"))
    total_pages = number(paging.get("totalPages")) or 0
    return {
        "rating": rating(summary.get("rating")),
        "ratings_count": number(summary.get("count")),
        "reviews_count": number(summary.get("commentCount")),
        "breakdown": _breakdown(payload.get("breakdown")),
        "languages": [{"language": clean(row.get("language")), "count": number(row.get("count"))}
                      for row in as_list(payload.get("languages")) if isinstance(row, dict)],
        "reviews": [_seller_review(row) for row in as_list(payload.get("list")) if isinstance(row, dict)],
        "pagination": {
            "page": page,
            "items_per_page": number(paging.get("perPage")) or per_page,
            "total_pages": total_pages,
            "total_count": number(summary.get("commentCount")) if exact_total and summary else (0 if not total_pages else None),
        },
    }


# ---- suggestions and brands ----------------------------------------------------------

def parse_suggestions(payload):
    """The suggestions call -> [{query, image}] in the site's order. (Its
    other lists, brands / categories / products / stores, came back empty for
    every query and storefront tried, so they are not returned.)"""
    out = []
    for row in as_list(as_dict(payload).get("suggestions")):
        if isinstance(row, dict) and clean(row.get("query")):
            out.append({"query": clean(row.get("query")), "image": clean(row.get("image_url"))})
    return out


def _brand(row, country, language):
    code = clean(str(row.get("code"))) if row.get("code") is not None else None
    return {"code": code, "name": clean(row.get("name")), "link": refs.brand_link(country, language, code),
            "products_count": number(row.get("count")) or None}


def parse_brands(payload, country, language):
    """The brand directory call -> (brands of this page, popular brands,
    is this the last page). A search answers under `brands`; the directory
    under `regularBrands`, with the site's popular brands on its first page.
    The directory carries no product counts (the site sends 0): null there."""
    payload = as_dict(payload)
    rows = payload.get("brands") if "brands" in payload else payload.get("regularBrands")
    brands = [_brand(row, country, language) for row in as_list(rows) if isinstance(row, dict)]
    popular = [_brand(row, country, language) for row in as_list(payload.get("popularBrands")) if isinstance(row, dict)]
    limit = number(g(payload, "brandFilters", "limit")) or 0
    last = bool(g(payload, "brandFilters", "lastPage")) or len(brands) < max(limit, 1)
    return brands, popular, last
