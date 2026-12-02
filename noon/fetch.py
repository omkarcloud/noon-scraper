"""noon transport: plain curl_cffi with chrome TLS on the JSON calls
www.noon.com's own pages make, plus one server-rendered page. No browser,
no login, no token. The site sits behind Akamai Bot Manager, which judges
the address: one session per request thread on the exit config.NOON_EXIT
names (a UAE home line in production; addresses outside the Gulf and Egypt
get the JSON calls reset), and a retryable failure drops the session, so
the retry rides a fresh exit. The last try of a call may ride
config.NOON_FALLBACK_EXIT instead.

Upstreams (every one answered on 2026-12-02):

  the catalog API   https://www.noon.com/_vs/nc/mp-customer-catalog-api/api/v3
    u/<path>?<query>    a result page: `u/search?q=`, a category path, a
                        brand code, a seller (`p-<id>`), each with the
                        filters (f[brand][]=…), the sort (sort[by], sort[dir])
                        and `page` the page's own links carry. 50 rows a page
                        (limit=50 is the one size every visitor is given).
                        Unknown path: 404 {"userMessage": "Page not found"}.
    u/<SKU>/p/          one product with every seller's offer. Unknown SKU,
                        a lower-case SKU and a variant's own SKU: the same 404.
    search?sku=a,b&limit=200
                        listing rows for up to 200 SKUs in one call; unknown
                        SKUs are left out.
    suggestions?q=      search suggestions.
    u/brands/paginated?b[page]&b[limit]&b[search]
                        the brand directory.

  the reviews API   https://www.noon.com/_vs/mp/mp-trust-api  (POST, JSON)
    seller-profile/seller-performance   {idPartner: "p-<id>"}; unknown: `null`
    seller-reviews/seller/list          {idPartner: <id>, page, perPage ≤ 100, …}
    product-reviews/ai-summary/get      {sku}
    product-reviews/sku/list            {sku, page, perPage ≤ 100, …}: answered
                        on 2026-11-28, refused with Akamai's 403 on every exit
                        since 2026-12-02. Kept as the fallback of the page below.

  related products  /_vs/mp/mp-customer-discovery-api/api/recommendation/cart/product?skus=

  the reviews page  /<country>-<language>/customer-reviews/<slug>/<SKU>/?page=N
                        &review_sort=&review_ratings=&review_images=&review_grouped=
                        server-rendered, 15 reviews a page, the same objects
                        the list call answers, inside the page's TanStack data
                        script. The slug must be the product's own (another
                        slug: 404). Saudi Arabia's pages answer 403 over plain
                        HTTP, so a Saudi request reads the UAE page (the
                        reviews of a product are the same in every country).

Every call carries the country's own header set (refs.COUNTRIES), the
x-locale of the language asked for, and one fixed x-visitor-id
(config.NOON_VISITOR_ID): the site sorts visitors into test groups by that
id, and the group decides the ranking, the total and the page size a call
is given, so page 2 follows page 1 only under the same id.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  NoonUpstreamError   transport failure (a reset connection included) / 5xx   retryable
  NoonBlocked         401 / 403 / 429, or a page where JSON was expected       retryable
  NoonBadRequest      the site rejected the parameters (400)                   never retried
  NoonNotFound        unknown product / category / brand / seller             never retried
"""
import json
import threading
import uuid

import config
import egress
from noon import refs
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import retry, sessions

IMPERSONATE = "chrome"
API_TIMEOUT = 30      # a result page is ~470 KB of JSON, about 90 KB on the wire
PAGE_TIMEOUT = 40     # the reviews page is ~690 KB of HTML

CATALOG = refs.SITE + "/_vs/nc/mp-customer-catalog-api/api/v3"
TRUST = refs.SITE + "/_vs/mp/mp-trust-api"
RELATED = refs.SITE + "/_vs/mp/mp-customer-discovery-api/api/recommendation/cart/product"

PAGE_SIZE = 50              # the site's own page size, and the only one every visitor group is given
REVIEWS_PAGE_SIZE = 15      # the reviews page's own
MAX_SELLER_REVIEWS = 100    # perPage above 100: HTTP 400 "Input should be less than or equal to 100"

# The headers of the page's own calls (samples/calls/p4-12-www_u_p_11365.request.json,
# captured 2026-11-28). The session adds what belongs to the impersonated browser:
# user-agent, the sec-ch-ua hints, accept-language, accept-encoding and the cookies.
CATALOG_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "cache-control": "no-cache, max-age=0, must-revalidate, no-store",
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "x-ab-test": "",
    "x-cms": "v2",
    "x-content": "desktop",
    "x-platform": "web",
}
# The POST calls of the reviews API add these two (samples/calls/p14-05-www_sku_images_list.request.json).
POST_HEADERS = {"content-type": "application/json", "origin": refs.SITE}
# A page opened by its link (samples/pages/14-….html.request.json, captured 2026-12-02).
PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,"
               "image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}
# The error-tracing headers the page's script adds to every call: a new trace
# id per call, as a page load makes one. The release is the site's build of 2026-12-02.
_TRACE_RELEASE = "com%404.1.48"
_TRACE_KEY = "7b7a99a633ce48be2de6269da900186c"

NOT_FOUND_MESSAGE = "Page not found"      # the catalog API's 404 body: {"userMessage": "Page not found"}


class NoonUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class NoonBlocked(NoonUpstreamError, Blocked):
    """401 / 403 / 429, or a page where JSON was expected — retryable."""


class NoonBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400) — never retried."""


class NoonNotFound(NotFound):
    """No such product, category, brand or seller — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). The calls are stateless: nothing a session earns is needed
# by the next call, so only the session itself is kept here.
_local = threading.local()


def _exit():
    """The exit this try rides: the knob, or the fallback on a call's last try."""
    if getattr(_local, "fallback", False) and config.NOON_FALLBACK_EXIT:
        return config.NOON_FALLBACK_EXIT
    return config.NOON_EXIT


def _build_session():
    _local.on_fallback = bool(getattr(_local, "fallback", False) and config.NOON_FALLBACK_EXIT)
    return egress.exit_session(_exit(), impersonate=IMPERSONATE)


def _session():
    return sessions.thread_session(_local, _build_session)


def _drop_session():
    """Close the thread's session so the retry rides a fresh exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only NoonUpstreamError (Blocked
    included) is retried, the last try on the fallback exit; NotFound and
    BadRequest surface at once. A session built on the fallback exit is not
    kept: the thread's next call starts on config.NOON_EXIT again."""
    try:
        return retry.run_flagged(fn, config, NoonUpstreamError, lambda e: _drop_session(), _local, flag="fallback")
    finally:
        if getattr(_local, "on_fallback", False):
            _drop_session()
            _local.on_fallback = False


# ---- headers -------------------------------------------------------------------------

def _trace_headers():
    trace = uuid.uuid4().hex
    return {
        "baggage": (f"sentry-environment=cloudrun,sentry-release={_TRACE_RELEASE},sentry-public_key={_TRACE_KEY},"
                    f"sentry-trace_id={trace},sentry-sample_rate=0.1,sentry-sampled=false"),
        "sentry-trace": f"{trace}-{uuid.uuid4().hex[:16]}-0",
    }


def call_headers(country, language, referer=None, post=False):
    """The headers of one JSON call from the storefront of `country` in
    `language`: the page's fixed set, the country's own zone headers, the
    locale, the fixed visitor id and a new trace id."""
    headers = dict(CATALOG_HEADERS)
    headers.update(refs.COUNTRIES[country]["headers"])
    headers["x-locale"] = refs.locale(country, language)
    headers["x-visitor-id"] = config.NOON_VISITOR_ID
    headers["referer"] = referer or f"{refs.SITE}/{refs.storefront(country, language)}/"
    headers.update(_trace_headers())
    if post:
        headers.update(POST_HEADERS)
    return headers


# ---- one request ---------------------------------------------------------------------

def _error_message(resp):
    """The message of a 400: the reviews API answers {"error": "perPage: Input should be …"}."""
    try:
        body = resp.json()
        return str(body.get("error") or body.get("userMessage") or body.get("detail") or "")[:200]
    except Exception:
        return ""


def _classify(resp, label):
    """A 200 passes. 404 -> NotFound; 400 -> BadRequest with the site's
    message; 401 / 403 / 429 -> Blocked (Akamai's "Access Denied"); anything
    else -> upstream error."""
    status = resp.status_code
    if status == 200:
        return
    if status == 404:
        raise NoonNotFound(f"{label} not found")
    if status == 400:
        raise NoonBadRequest(_error_message(resp) or f"the site rejected {label}")
    if status in (401, 403, 429):
        raise NoonBlocked(f"HTTP {status} for {label}")
    raise NoonUpstreamError(f"HTTP {status} for {label}")


def _decoded(resp, label):
    try:
        return resp.json()
    except Exception:
        raise NoonBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")


def _get_json(url, headers, label, timeout=API_TIMEOUT):
    def once():
        try:
            resp = _session().get(url, headers=headers, timeout=timeout)
        except Exception as e:
            raise NoonUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        _classify(resp, label)
        return _decoded(resp, label)
    return _retrying(once)


def _post_json(url, body, headers, label, timeout=API_TIMEOUT, tries=None):
    """POST a JSON body the way the page does (compact, no spaces)."""
    def once():
        try:
            resp = _session().post(url, data=json.dumps(body, separators=(",", ":")), headers=headers, timeout=timeout)
        except Exception as e:
            raise NoonUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        _classify(resp, label)
        return _decoded(resp, label)
    if tries == 1:
        try:
            return once()
        except NoonUpstreamError:
            _drop_session()
            raise
    return _retrying(once)


# ---- the catalog API -----------------------------------------------------------------

def fetch_listing(country, language, path, pairs, page=1):
    """One result page of a catalog path ('search', a category path, a brand
    code, 'p-<id>', or a mix the site's links make: '<category>/<brand>',
    '<category>/p-<id>'). `pairs` is the query as [(key, value)] in the
    site's own form (q, f[brand][], f[price][min], sort[by], sort[dir])."""
    path = path.strip("/")
    query = refs.catalog_query(list(pairs) + [("limit", PAGE_SIZE), ("page", page)])
    sent = refs.category_path_in_link(path)      # a category code may carry spaces: 'Herbs & Spices' -> 'Herbs%20&%20Spices'
    url = f"{CATALOG}/u/{sent}{'' if path == 'search' else '/'}?{query}"
    page_path = "search/" if path == "search" else sent + "/"
    referer = f"{refs.SITE}/{refs.storefront(country, language)}/{page_path}"
    payload = _get_json(url, call_headers(country, language, referer), f"listing {path!r}")
    if not isinstance(payload, dict) or "hits" not in payload:
        # a path that is a page of another kind (a product, the home page) is not a listing
        raise NoonNotFound(f"listing {path!r} not found")
    return payload


def fetch_product(country, language, sku):
    """One product with its variants and every seller's offer."""
    url = f"{CATALOG}/u/{sku}/p/"
    payload = _get_json(url, call_headers(country, language), f"product {sku}")
    if not isinstance(payload, dict) or not isinstance(payload.get("product"), dict):
        raise NoonUpstreamError(f"product {sku} answered without a product: {str(payload)[:120]!r}")
    return payload


def fetch_bulk(country, language, skus):
    """Listing rows of up to refs.MAX_BULK_SKUS SKUs in one call (unknown SKUs are left out)."""
    query = refs.catalog_query([("sku", ",".join(skus)), ("limit", refs.MAX_BULK_SKUS)])
    payload = _get_json(f"{CATALOG}/search?{query}".replace("%2C", ","), call_headers(country, language), "bulk products")
    if not isinstance(payload, dict) or "hits" not in payload:
        raise NoonUpstreamError(f"bulk products answered without rows: {str(payload)[:120]!r}")
    return payload


def fetch_suggestions(country, language, query):
    referer = f"{refs.SITE}/{refs.storefront(country, language)}/search/?{refs.catalog_query([('q', query)])}"
    payload = _get_json(f"{CATALOG}/suggestions?{refs.catalog_query([('q', query)])}",
                        call_headers(country, language, referer), "suggestions")
    if not isinstance(payload, dict):
        raise NoonUpstreamError(f"suggestions answered {str(payload)[:120]!r}")
    return payload


def fetch_brands(country, language, page=1, limit=50, search=None):
    """One page of the brand directory, or the brands matching `search`."""
    pairs = [("b[search]", search)] if search else []
    pairs += [("b[page]", page), ("b[limit]", limit)]
    payload = _get_json(f"{CATALOG}/u/brands/paginated?{refs.catalog_query(pairs)}",
                        call_headers(country, language), "brands")
    if not isinstance(payload, dict):
        raise NoonUpstreamError(f"brands answered {str(payload)[:120]!r}")
    return payload


def fetch_related(country, language, sku):
    """The products the site recommends next to one product (a listing answer)."""
    payload = _get_json(f"{RELATED}?{refs.catalog_query([('skus', sku)])}",
                        call_headers(country, language), f"related products of {sku}")
    if not isinstance(payload, dict):
        raise NoonUpstreamError(f"related products answered {str(payload)[:120]!r}")
    return payload


# ---- the reviews API -----------------------------------------------------------------

def fetch_seller_profile(country, language, seller):
    """A seller's profile; None for a seller the site does not know (it answers `null`)."""
    referer = refs.seller_link(country, language, seller)
    return _post_json(f"{TRUST}/seller-profile/seller-performance", {"idPartner": seller},
                      call_headers(country, language, referer, post=True), f"seller {seller}")


def fetch_seller_reviews(country, language, seller, page=1, per_page=10, sort="time", ratings=None, lang="xx"):
    body = {"idPartner": refs.seller_number(seller), "ratings": ratings or [5, 4, 3, 2, 1], "lang": lang,
            "provideBreakdown": True, "sortFilter": sort, "page": page, "perPage": per_page}
    payload = _post_json(f"{TRUST}/seller-reviews/seller/list", body,
                         call_headers(country, language, refs.seller_link(country, language, seller), post=True),
                         f"reviews of seller {seller}")
    if not isinstance(payload, dict):
        raise NoonUpstreamError(f"seller reviews answered {str(payload)[:120]!r}")
    return payload


def fetch_review_summary(country, language, sku, referer=None):
    """The site's own AI digest of a product's reviews: {showSummary, reviewsSummary}."""
    return _post_json(f"{TRUST}/product-reviews/ai-summary/get", {"sku": sku},
                      call_headers(country, language, referer, post=True), f"review summary of {sku}", tries=1)


def fetch_reviews_json(country, language, sku, brand_code, page=1, sort="helpful", ratings=None,
                       with_images=False, grouped=True):
    """The reviews list call (the fallback of the reviews page): one try, since
    the site has refused it on every exit since 2026-12-02."""
    body = {"sku": sku, "lang": "xx", "ratings": ratings or [1, 2, 3, 4, 5], "provideBreakdown": True, "page": page,
            "perPage": REVIEWS_PAGE_SIZE, "sortFilter": sort, "imagesFilter": bool(with_images),
            "grouped": bool(grouped), "verifiedPurchase": False}
    if brand_code:
        body["brandCode"] = brand_code
    payload = _post_json(f"{TRUST}/product-reviews/sku/list", body, call_headers(country, language, post=True),
                         f"reviews of {sku}", tries=1)
    if not isinstance(payload, dict):
        raise NoonUpstreamError(f"reviews answered {str(payload)[:120]!r}")
    return payload


# ---- the reviews page ----------------------------------------------------------------

def reviews_page_query(page=1, sort="helpful", ratings=None, with_images=False, grouped=True):
    """The reviews page's own query (reviews-*.js): a param is written only
    when it differs from the page's default, as the page itself does."""
    pairs = []
    if page and page > 1:
        pairs.append(("page", page))
    if not grouped:
        pairs.append(("review_grouped", 0))
    if with_images:
        pairs.append(("review_images", 1))
    if ratings and sorted(ratings) != [1, 2, 3, 4, 5]:
        pairs.append(("review_ratings", ",".join(str(r) for r in sorted(ratings))))
    if sort and sort != "helpful":
        pairs.append(("review_sort", sort))
    return refs.catalog_query(pairs).replace("%2C", ",")


def fetch_reviews_page(country, language, slug, sku, **filters):
    """The customer-reviews page of a product -> its HTML. A slug that is not
    the product's own answers 404 (NoonNotFound)."""
    query = reviews_page_query(**filters)
    url = refs.SITE + refs.reviews_path(country, language, slug, sku) + (f"?{query}" if query else "")
    label = f"reviews page of {sku}"

    def once():
        try:
            resp = _session().get(url, headers=PAGE_HEADERS, timeout=PAGE_TIMEOUT)
        except Exception as e:
            raise NoonUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        _classify(resp, label)
        return resp.text
    return _retrying(once)
