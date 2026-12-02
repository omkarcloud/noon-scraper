"""Reference resolvers, the country table and the link builders for /noon/*.

ONE param per input: `sku` takes a noon SKU or a product link, `seller` a
seller id or a seller link, `category` a category path or a category link,
`brand` a brand code or a brand link, `query` a search text or a search link.
Resolvers raise ValueError with a message for the caller (RefField turns it
into a 400).

Identifier shapes (seen in the site's answers, 2026-12-02):
  * SKU      N70211544V (N + 8 digits + a letter) or Z + 20 hex digits + Z
             (fashion, marketplace listings). Upper case only: the site
             answers 404 for the lower-case form, and for a variant's own
             SKU (N70211544V-1).
  * seller   p-11365 in links and in the listing path, p_11365 in the seller
             filter, 11365 in the review calls.
  * category its path under the site root:
             electronics-and-mobiles/mobiles-and-accessories/mobiles-20905
             The path is the site's own code and is kept as given: some codes
             carry capitals, spaces, "&" or parentheses (fashion/men-31225/
             shoes-17421/loafers-and-Moccasins-23293, grocery-store/Herbs & Spices;
             166 of the 6,480 categories of one answer on 2026-12-02), and the
             site's own links write them so (Herbs%20&%20Spices).
  * brand    its code: apple, anne_klein

A page link starts with the storefront: /uae-en/, /saudi-ar/, /egypt-en/ ...
(country word + language). The catalog API takes the path after it as it is,
and writes filters the way the page's links do: f[brand][]=apple,
f[price][min]=100, sort[by]=price&sort[dir]=asc.
"""
import re
from urllib.parse import parse_qsl, quote, unquote, urlparse

SITE = "https://www.noon.com"
IMAGE_HOST = "https://f.nooncdn.com/p/"

# country code -> what the country's own pages send with every call (read from
# each storefront's HTML, where the page keeps its `headers` object, on
# 2026-11-28 and 2026-12-02). Kuwait, Qatar, Bahrain and Oman are served from
# the UAE catalog (x-mp-country: ae) at their own prices; Oman's page sends
# Qatar's zone, as the site does.
COUNTRIES = {
    "ae": {"word": "uae", "name": "United Arab Emirates", "currency": "AED", "headers": {
        "x-border-enabled": "true", "x-ecom-zonecode": "AE_DXB-S14", "x-lat": "251998495", "x-lng": "552715985",
        "x-mp-country": "ae", "x-rocket-enabled": "true", "x-rocket-zonecode": "W00068765A"}},
    "sa": {"word": "saudi", "name": "Saudi Arabia", "currency": "SAR", "headers": {
        "x-border-enabled": "true", "x-ecom-zonecode": "SA-RUH-S17", "x-lat": "247311382", "x-lng": "466700814",
        "x-mp-country": "sa", "x-rocket-enabled": "true", "x-rocket-zonecode": "W00083496A"}},
    "eg": {"word": "egypt", "name": "Egypt", "currency": "EGP", "headers": {
        "x-ecom-zonecode": "EG-CAI-S10", "x-lat": "300631437", "x-lng": "312205224", "x-mp-country": "eg"}},
    "kw": {"word": "kuwait", "name": "Kuwait", "currency": "KWD", "headers": {
        "x-border-enabled": "true", "x-ecom-zonecode": "KW_KWI-WC", "x-lat": "293793225", "x-lng": "479749372",
        "x-mp-country": "ae"}},
    "qa": {"word": "qatar", "name": "Qatar", "currency": "QAR", "headers": {
        "x-border-enabled": "true", "x-ecom-zonecode": "QR_DOH-WC", "x-lat": "252869035", "x-lng": "515327168",
        "x-mp-country": "ae"}},
    "bh": {"word": "bahrain", "name": "Bahrain", "currency": "BHD", "headers": {
        "x-border-enabled": "true", "x-ecom-zonecode": "BH_BAH-WC", "x-lat": "262339607", "x-lng": "505755322",
        "x-mp-country": "ae"}},
    "om": {"word": "oman", "name": "Oman", "currency": "OMR", "headers": {
        "x-border-enabled": "true", "x-ecom-zonecode": "QR_DOH-WC", "x-lat": "252869035", "x-lng": "515327168",
        "x-mp-country": "ae"}},
}
LANGUAGES = ("en", "ar")
DEFAULT_COUNTRY, DEFAULT_LANGUAGE = "ae", "en"
_WORDS = {entry["word"]: code for code, entry in COUNTRIES.items()}

# The private-use glyphs the site prints for its currency symbols.
CURRENCY_GLYPHS = {"": "AED", "": "SAR"}

# ---- sorts and fixed filters (the values the site's own pages offer) -------------------

# public value -> (sort[by], sort[dir]); read from the result page's script
# (ProductListDesktop: popularity-desc, price-desc, price-asc, new_arrivals-desc,
# best_rating-desc). The site ignores any other token.
SORTS = {
    "recommended": ("popularity", "desc"),
    "price_low": ("price", "asc"),
    "price_high": ("price", "desc"),
    "newest": ("new_arrivals", "desc"),
    "rating": ("best_rating", "desc"),
}
_SORT_NAMES = {pair: name for name, pair in SORTS.items()}

FULFILLMENT = {"supermall": "rocket", "express": "express", "global": "global"}    # f[fulfillment][]
DELIVERY = {"today": "sdd", "tomorrow": "ndd"}                                    # f[delivery_date][]
PRICE_DROP = {"7_days": "7_days", "30_days": "30_days", "365_days": "365_days"}    # f[min_offer_price][]
NEW_ARRIVALS = {"7_days": "7_days", "30_days": "30_days", "60_days": "60_days"}    # f[new_arrivals][]

# product reviews: public value -> the page's review_sort token
REVIEW_SORTS = {"helpful": "helpful", "newest": "time", "highest": "high", "lowest": "low"}
# seller reviews: the call's own default is the newest first
SELLER_REVIEW_SORTS = {"newest": "time", "highest": "high", "lowest": "low", "helpful": "helpful"}

# Facets that have a param of their own: `filters` does not take them.
NAMED_FACETS = {"brand": "brand", "partner": "seller", "price": "min_price / max_price",
                "product_rating": "min_rating", "fulfillment": "fulfillment", "delivery_date": "delivery",
                "deal_tag": "deal", "min_offer_price": "price_drop", "new_arrivals": "new_arrivals",
                "category": "category"}

_SKU_RE = re.compile(r"^(?:N[0-9]{8}[A-Z]|Z[0-9A-F]{20}Z|[A-Z][A-Z0-9]{7,23})$")
_SKU_IN_LINK_RE = re.compile(r"/([A-Za-z][A-Za-z0-9]{7,23})/p(?:/|$)")
_REVIEWS_LINK_RE = re.compile(r"/customer-reviews/[^/]+/([A-Za-z][A-Za-z0-9]{7,23})(?:/|$)")
_SELLER_RE = re.compile(r"^p[-_]?([0-9]{1,12})$", re.I)
_SELLER_IN_LINK_RE = re.compile(r"(?:^|/)p-([0-9]{1,12})(?:/|$)")
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_ &()-]*$")
_BRAND_RE = re.compile(r"^[a-z0-9_][a-z0-9_-]{0,79}$")
_FACET_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
_FACET_VALUE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}$")
_STOREFRONT_RE = re.compile(r"^/(" + "|".join(_WORDS) + r")-(en|ar)(?=/|$)")
# First path words of pages that are not a category.
_NOT_A_CATEGORY = {"search", "seller", "customer-reviews", "reviews", "cart", "wishlist", "checkout", "account"}

MAX_BULK_SKUS = 200          # one call returned 200 of 200 SKUs on 2026-11-28; 250 answered 200
MAX_FILTERS = 12


# ---- storefronts ---------------------------------------------------------------------

def storefront(country, language):
    """'ae', 'en' -> 'uae-en', the first path word of that country's pages."""
    return f"{COUNTRIES[country]['word']}-{language}"


def locale(country, language):
    """'ae', 'en' -> 'en-ae', the x-locale header the country's pages send."""
    return f"{language}-{country}"


def currency(country):
    return COUNTRIES[country]["currency"]


def _noon_link(value):
    """The parsed link when `value` is a noon.com link, None when it is not a
    link at all; another site's link raises."""
    value = (value or "").strip()
    if value.startswith("//"):
        value = "https:" + value
    if not value.lower().startswith(("http://", "https://")):
        if re.match(r"^(www\.)?noon\.com/", value, re.I):
            value = "https://" + value
        else:
            return None
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if host != "noon.com" and not host.endswith(".noon.com"):
        raise ValueError("Must be a noon.com link.")
    return parsed


def link_storefront(value):
    """(country, language) a noon link names in its first path word
    ('/saudi-ar/...' -> ('sa', 'ar')); (None, None) for anything else."""
    try:
        parsed = _noon_link(value)
    except ValueError:
        return None, None
    match = _STOREFRONT_RE.match(parsed.path) if parsed else None
    if not match:
        return None, None
    return _WORDS[match.group(1)], match.group(2)


def _page_path(parsed):
    """A link's path without its storefront word and outer slashes, its
    percent-escapes read ('Herbs%20&%20Spices' -> 'Herbs & Spices')."""
    return _STOREFRONT_RE.sub("", unquote(parsed.path)).strip("/")


# ---- products ------------------------------------------------------------------------

def resolve_product(value):
    """A SKU or a noon product / reviews link -> the SKU, upper case."""
    value = (value or "").strip()
    parsed = _noon_link(value)
    if parsed is not None:
        match = _SKU_IN_LINK_RE.search(parsed.path) or _REVIEWS_LINK_RE.search(parsed.path)
        if not match:
            raise ValueError("Must be a noon product link (https://www.noon.com/uae-en/<name>/<SKU>/p/).")
        return match.group(1).upper()
    candidate = value.upper()
    if _SKU_RE.match(candidate):
        return candidate
    raise ValueError("Must be a noon SKU (N70211544V) or a noon product link.")


def resolve_skus(value):
    """'N1..., N2...' (SKUs or product links, comma separated) -> the SKUs in
    order, without repeats."""
    out = []
    for part in str(value or "").split(","):
        part = part.strip()
        if not part:
            continue
        sku = resolve_product(part)
        if sku not in out:
            out.append(sku)
    if not out:
        raise ValueError("Give at least one SKU.")
    if len(out) > MAX_BULK_SKUS:
        raise ValueError(f"At most {MAX_BULK_SKUS} SKUs in one call.")
    return out


def product_link(country, language, slug, sku, offer_code=None):
    if not sku:
        return None
    base = f"{SITE}/{storefront(country, language)}/{slug or 'product'}/{sku}/p/"
    return f"{base}?o={offer_code}" if offer_code else base


def reviews_path(country, language, slug, sku):
    return f"/{storefront(country, language)}/customer-reviews/{slug}/{sku}/"


def page_link(country, language, path):
    """The page of a site path ('/apple', 'best-sellers/smartphones') in a storefront."""
    path = str(path or "").strip("/")
    if not path:
        return None
    return f"{SITE}/{storefront(country, language)}/{path}/"


def image_link(key):
    """An image key ('pzsku/…/45/_/…/<id>') -> its link on the image host."""
    if not key or not isinstance(key, str):
        return None
    if key.startswith(("http://", "https://")):
        return key
    return f"{IMAGE_HOST}{key}.jpg"


# ---- sellers -------------------------------------------------------------------------

def resolve_seller(value):
    """'p-11365', 'p_11365', '11365' or a noon seller link -> 'p-11365'."""
    value = (value or "").strip()
    parsed = _noon_link(value)
    if parsed is not None:
        match = _SELLER_IN_LINK_RE.search(parsed.path)
        if not match:
            raise ValueError("Must be a noon seller link (https://www.noon.com/uae-en/seller/p-11365/).")
        return f"p-{int(match.group(1))}"
    match = _SELLER_RE.match(value) or re.match(r"^([0-9]{1,12})$", value)
    if not match:
        raise ValueError("Must be a noon seller id (p-11365) or a noon seller link.")
    return f"p-{int(match.group(1))}"


def seller_number(seller):
    """'p-11365' -> 11365 (the review calls take the number)."""
    return int(str(seller).split("-", 1)[1])


def seller_filter(seller):
    """'p-11365' -> 'p_11365', the value of the seller filter."""
    return str(seller).replace("-", "_")


def seller_from_code(code):
    """A partner code as the answers write it ('p-9404', 'p_9404') -> 'p-9404'; None for anything else."""
    match = _SELLER_RE.match(str(code or "").strip())
    return f"p-{int(match.group(1))}" if match else None


def seller_link(country, language, seller):
    return f"{SITE}/{storefront(country, language)}/seller/{seller}/" if seller else None


# ---- categories and brands -----------------------------------------------------------

def _category_path(path):
    parts = [part.strip() for part in str(path or "").strip().strip("/").split("/") if part.strip()]
    if not parts or parts[0].lower() in _NOT_A_CATEGORY or len(parts) > 8:
        return None
    if not all(_SEGMENT_RE.match(part) for part in parts):
        return None
    if _SELLER_RE.match(parts[0]) or parts[-1].lower() == "p":
        return None
    return "/".join(parts)


def resolve_category(value):
    """A category path ('electronics-and-mobiles/mobiles-and-accessories') or
    a noon category link -> the path, without outer slashes."""
    value = (value or "").strip()
    parsed = _noon_link(value)
    path = _category_path(_page_path(parsed) if parsed is not None else value)
    if not path:
        raise ValueError("Must be a noon category path (electronics-and-mobiles/mobiles-and-accessories/mobiles-20905) "
                         "or a noon category link.")
    return path


def category_path_in_link(path):
    """A category path as the site's own links write it: 'Herbs & Spices' -> 'Herbs%20&%20Spices'."""
    return quote(str(path or ""), safe="/&()")


def category_link(country, language, path):
    return page_link(country, language, category_path_in_link(path))


def resolve_brand(value):
    """A brand code ('apple') or a noon brand link -> the code. A brand link
    inside a category (.../mobiles-20905/apple/) names the brand last."""
    value = (value or "").strip()
    parsed = _noon_link(value)
    if parsed is not None:
        path = _category_path(_page_path(parsed))
        if not path:
            raise ValueError("Must be a noon brand link (https://www.noon.com/uae-en/apple/).")
        return path.rsplit("/", 1)[-1].lower()
    code = value.lower().replace(" ", "_")
    if not _BRAND_RE.match(code):
        raise ValueError("Must be a noon brand code (apple) or a noon brand link.")
    return code


def resolve_brands(value):
    """'apple, samsung' -> ['apple', 'samsung'] (brand codes, at most 10)."""
    out = []
    for part in str(value or "").split(","):
        if part.strip():
            code = resolve_brand(part)
            if code not in out:
                out.append(code)
    if not out:
        raise ValueError("Give at least one brand code.")
    if len(out) > 10:
        raise ValueError("At most 10 brands.")
    return out


def brand_link(country, language, code):
    return page_link(country, language, code)


# ---- filters -------------------------------------------------------------------------

def resolve_filters(value):
    """'mobile_storage:512_gb,colour_family:black' -> [['colour_family',
    'black'], ['mobile_storage', '512_gb']] (sorted, so the same filters
    always make the same call). The codes are the ones an answer lists under
    `filters`. A filter that has a param of its own is refused by name."""
    out = []
    for part in str(value or "").split(","):
        part = part.strip()
        if not part:
            continue
        code, sep, option = part.partition(":")
        code, option = code.strip().lower(), option.strip()
        if not sep or not _FACET_RE.match(code) or not _FACET_VALUE_RE.match(option):
            raise ValueError("Write each filter as code:value (mobile_storage:512_gb), comma separated; "
                             "the codes and values are in an answer's `filters`.")
        if code in NAMED_FACETS:
            raise ValueError(f"'{code}' has a param of its own: {NAMED_FACETS[code]}.")
        if [code, option] not in out:
            out.append([code, option])
    if not out:
        raise ValueError("Write each filter as code:value (mobile_storage:512_gb).")
    if len(out) > MAX_FILTERS:
        raise ValueError(f"At most {MAX_FILTERS} filters.")
    return sorted(out)


def resolve_deal(value):
    """A deal code as an answer's `filters` lists it under `deal_tag` ('yfs-mega')."""
    code = (value or "").strip().lower()
    if not re.match(r"^[a-z0-9][a-z0-9 ._-]{0,79}$", code):         # '11.11 mega deal' is one (2026-12-02)
        raise ValueError("Must be a deal code from an answer's `filters` (the `deal_tag` filter).")
    return code


# ---- a listing link, read into this API's own params ---------------------------------

def listing_link_params(value, path_is="category"):
    """A noon listing link (search, category, brand or seller page, with the
    filters and the sort its query carries) -> {this API's param: text}, for a
    schema to use where the caller left the param out. `path_is` says what
    the link's path names for the endpoint: 'category' or 'brand' (the last
    path word is the brand, the words before it the category). None when
    `value` is not a noon link."""
    try:
        parsed = _noon_link(value)
    except ValueError:
        return None
    if parsed is None:
        return None
    out = {}
    country, language = link_storefront(value)
    if country:
        out["country"], out["language"] = country, language
    words = [word for word in _page_path(parsed).split("/") if word]
    sellers = [word for word in words if _SELLER_RE.match(word)]
    if sellers:
        out["seller"] = seller_from_code(sellers[0])
    words = [word for word in words if not _SELLER_RE.match(word) and word.lower() not in ("search", "seller")]
    if words and path_is == "brand":
        out["brand"] = words.pop().lower()
    if words:
        path = _category_path("/".join(words))
        if path:
            out["category"] = path
    facets, extra, sort_by, sort_dir = {}, [], None, None
    for key, option in parse_qsl(parsed.query, keep_blank_values=False):
        if key == "q":
            out["query"] = option
        elif key == "page":
            out["page"] = option
        elif key == "sort[by]":
            sort_by = option
        elif key == "sort[dir]":
            sort_dir = option
        else:
            match = re.match(r"^f\[([a-z0-9_]+)\](?:\[(\w*)\])?$", key)
            if match:
                facets.setdefault(match.group(1), []).append((match.group(2) or "", option))
    if sort_by:
        name = _SORT_NAMES.get((sort_by, sort_dir or "desc"))
        if name:
            out["sort"] = name
    for code, pairs in facets.items():
        options = [option for _, option in pairs]
        if code == "brand":
            out.setdefault("brand", ",".join(options))
        elif code == "partner":
            out.setdefault("seller", seller_from_code(options[0]) or options[0])
        elif code == "price":
            for bound, option in pairs:
                if bound in ("min", "max"):
                    out[f"{bound}_price"] = option
        elif code == "product_rating":
            for bound, option in pairs:
                if bound == "min":
                    out["min_rating"] = option
        elif code == "fulfillment":
            out["fulfillment"] = _public(FULFILLMENT, options[0])
        elif code == "delivery_date":
            out["delivery"] = _public(DELIVERY, options[0])
        elif code == "deal_tag":
            out["deal"] = options[0]
        elif code == "min_offer_price":
            out["price_drop"] = options[0]
        elif code == "new_arrivals":
            out["new_arrivals"] = options[0]
        elif code != "category":
            extra += [f"{code}:{option}" for option in options]
    if extra:
        out["filters"] = ",".join(extra)
    return out


def _public(table, token):
    for name, upstream in table.items():
        if upstream == token:
            return name
    return token


# ---- the catalog query, as the page's links write it ---------------------------------

def catalog_query(pairs):
    """[(key, value)] -> 'q=iphone&f[brand][]=apple': values percent-encoded,
    the square brackets of a filter key left as the site's links write them."""
    return "&".join(f"{quote(str(key), safe='[]')}={quote(str(value), safe='')}"
                    for key, value in pairs if value is not None)
