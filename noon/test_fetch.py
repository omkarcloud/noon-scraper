"""Offline tests for the noon transport: what each call sends, how an answer
is classified, and what a retry does. A fake session stands in for curl.

    python -m pytest noon/test_fetch.py -q
"""
import json
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from noon import fetch, refs  # noqa: E402
from scraper_utils.testing import hosted_only  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
DENIED = open(os.path.join(FX, "blocked_access_denied.html"), encoding="utf-8").read()


class Answer:
    def __init__(self, status=200, body=None, text=None):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else json.dumps(body)
        self.headers = {}

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


class Session:
    """Answers its calls from a list (an Exception in the list is raised)."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []
        self.closed = False

    def _next(self, method, url, **kw):
        self.calls.append(SimpleNamespace(method=method, url=url, **kw))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def get(self, url, **kw):
        return self._next("GET", url, **kw)

    def post(self, url, **kw):
        return self._next("POST", url, **kw)

    def close(self):
        self.closed = True


@pytest.fixture
def wire(monkeypatch):
    """Install one fake session per `built` entry; no sleeping between tries."""
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    monkeypatch.setattr(config, "MAX_RETRIES", 3)
    fetch._local.session = None
    built = []

    def install(*sessions):
        queue = list(sessions)

        def build(exit=None, impersonate=None):
            sess = queue.pop(0)
            sess.exit = exit
            built.append(sess)
            return sess
        monkeypatch.setattr(fetch.egress, "exit_session", build)
        return built
    yield install
    fetch._local.session = None


# ---- headers --------------------------------------------------------------------------

def test_call_headers_carry_the_countrys_own_set():
    headers = fetch.call_headers("ae", "en")
    assert headers["x-locale"] == "en-ae" and headers["x-mp-country"] == "ae"
    assert headers["x-ecom-zonecode"] == "AE_DXB-S14" and headers["x-rocket-zonecode"] == "W00068765A"
    assert headers["x-visitor-id"] == config.NOON_VISITOR_ID
    assert headers["accept"] == "application/json, text/plain, */*" and headers["x-platform"] == "web"
    assert headers["referer"] == "https://www.noon.com/uae-en/"
    assert "content-type" not in headers and "user-agent" not in headers and "accept-language" not in headers
    kuwait = fetch.call_headers("kw", "ar", referer="https://www.noon.com/kuwait-ar/apple/", post=True)
    assert kuwait["x-locale"] == "ar-kw" and kuwait["x-mp-country"] == "ae" and kuwait["x-ecom-zonecode"] == "KW_KWI-WC"
    assert "x-rocket-zonecode" not in kuwait and kuwait["referer"].endswith("/kuwait-ar/apple/")
    assert kuwait["content-type"] == "application/json" and kuwait["origin"] == "https://www.noon.com"
    egypt = fetch.call_headers("eg", "en")
    assert egypt["x-mp-country"] == "eg" and "x-border-enabled" not in egypt


def test_every_call_gets_a_new_trace_id():
    first, second = fetch.call_headers("ae", "en"), fetch.call_headers("ae", "en")
    assert first["sentry-trace"] != second["sentry-trace"]
    trace = first["sentry-trace"].split("-")[0]
    assert len(trace) == 32 and f"sentry-trace_id={trace}," in first["baggage"]


def test_reviews_page_query_writes_only_what_differs_from_the_page():
    assert fetch.reviews_page_query() == ""
    assert fetch.reviews_page_query(page=1, sort="helpful", ratings=[1, 2, 3, 4, 5], with_images=False, grouped=True) == ""
    assert fetch.reviews_page_query(page=3, sort="time", ratings=[2, 1], with_images=True, grouped=False) == (
        "page=3&review_grouped=0&review_images=1&review_ratings=1,2&review_sort=time")


# ---- what each call sends -------------------------------------------------------------

def test_listing_call(wire):
    sess = Session([Answer(body={"hits": [], "nbHits": 0})])
    wire(sess)
    fetch.fetch_listing("sa", "ar", "search", [("q", "air fryer"), ("f[brand][]", "apple")], page=2)
    call = sess.calls[0]
    assert call.url == ("https://www.noon.com/_vs/nc/mp-customer-catalog-api/api/v3/u/search"
                        "?q=air%20fryer&f[brand][]=apple&limit=50&page=2")
    assert call.headers["x-locale"] == "ar-sa" and call.headers["referer"] == "https://www.noon.com/saudi-ar/search/"
    assert sess.exit == config.NOON_EXIT


def test_listing_paths(wire):
    sess = Session([Answer(body={"hits": []}), Answer(body={"hits": []})])
    wire(sess)
    fetch.fetch_listing("ae", "en", "electronics-and-mobiles/apple", [], 1)
    fetch.fetch_listing("ae", "en", "/p-9404/", [("sort[by]", "price"), ("sort[dir]", "asc")], 1)
    assert sess.calls[0].url.endswith("/u/electronics-and-mobiles/apple/?limit=50&page=1")
    assert sess.calls[1].url.endswith("/u/p-9404/?sort[by]=price&sort[dir]=asc&limit=50&page=1")


def test_a_category_code_is_sent_the_way_the_sites_links_write_it(wire):
    sess = Session([Answer(body={"hits": []}), Answer(body={"hits": []})])
    wire(sess)
    fetch.fetch_listing("ae", "en", "grocery-store/Herbs & Spices", [("q", "salt")], 1)
    fetch.fetch_listing("ae", "en", "fashion/men-31225/shoes-17421/loafers-and-Moccasins-23293", [], 1)
    assert sess.calls[0].url.endswith("/u/grocery-store/Herbs%20&%20Spices/?q=salt&limit=50&page=1")
    assert sess.calls[0].headers["referer"] == "https://www.noon.com/uae-en/grocery-store/Herbs%20&%20Spices/"
    assert sess.calls[1].url.endswith("/u/fashion/men-31225/shoes-17421/loafers-and-Moccasins-23293/?limit=50&page=1")


def test_a_path_that_is_not_a_listing_is_not_found(wire):
    wire(Session([Answer(body={"product": {}, "type": "detail"})]))
    with pytest.raises(fetch.NoonNotFound):
        fetch.fetch_listing("ae", "en", "N70211544V/p", [], 1)


def test_product_bulk_related_suggestions_and_brands_calls(wire):
    sess = Session([Answer(body={"product": {"sku": "N1"}}), Answer(body={"hits": []}), Answer(body={"hits": []}),
                    Answer(body={"suggestions": []}), Answer(body={"brands": []})])
    wire(sess)
    fetch.fetch_product("ae", "en", "N70211544V")
    fetch.fetch_bulk("ae", "en", ["N1", "N2"])
    fetch.fetch_related("ae", "en", "N70211544V")
    fetch.fetch_suggestions("ae", "en", "ايفون")
    fetch.fetch_brands("ae", "en", page=2, limit=100, search="sam")
    urls = [call.url for call in sess.calls]
    assert urls[0] == "https://www.noon.com/_vs/nc/mp-customer-catalog-api/api/v3/u/N70211544V/p/"
    assert urls[1] == "https://www.noon.com/_vs/nc/mp-customer-catalog-api/api/v3/search?sku=N1,N2&limit=200"
    assert urls[2] == "https://www.noon.com/_vs/mp/mp-customer-discovery-api/api/recommendation/cart/product?skus=N70211544V"
    assert urls[3].endswith("/api/v3/suggestions?q=%D8%A7%D9%8A%D9%81%D9%88%D9%86")
    assert urls[4].endswith("/u/brands/paginated?b[search]=sam&b[page]=2&b[limit]=100")


def test_seller_and_review_calls_post_compact_json(wire):
    sess = Session([Answer(body={"sellerName": "x"}), Answer(body={"list": []}), Answer(body={"list": []}),
                    Answer(body={"showSummary": True})])
    wire(sess)
    fetch.fetch_seller_profile("ae", "en", "p-11365")
    fetch.fetch_seller_reviews("ae", "en", "p-11365", page=2, per_page=100, sort="low", ratings=[1], lang="ar")
    fetch.fetch_reviews_json("ae", "en", "N1", "apple", page=3, sort="time", ratings=[1, 2], with_images=True, grouped=False)
    fetch.fetch_review_summary("ae", "en", "N1")
    profile, reviews, listing, summary = sess.calls
    assert profile.url.endswith("/mp-trust-api/seller-profile/seller-performance") and profile.data == '{"idPartner":"p-11365"}'
    assert profile.headers["content-type"] == "application/json" and profile.headers["referer"].endswith("/seller/p-11365/")
    assert json.loads(reviews.data) == {"idPartner": 11365, "ratings": [1], "lang": "ar", "provideBreakdown": True,
                                        "sortFilter": "low", "page": 2, "perPage": 100}
    assert json.loads(listing.data) == {"sku": "N1", "lang": "xx", "ratings": [1, 2], "provideBreakdown": True, "page": 3,
                                        "perPage": 15, "sortFilter": "time", "imagesFilter": True, "grouped": False,
                                        "verifiedPurchase": False, "brandCode": "apple"}
    assert ", " not in listing.data and summary.data == '{"sku":"N1"}'


def test_reviews_page_is_opened_like_a_page(wire):
    sess = Session([Answer(text="<html>reviews</html>")])
    wire(sess)
    html = fetch.fetch_reviews_page("eg", "ar", "some-slug", "N1", page=2, sort="low")
    call = sess.calls[0]
    assert html == "<html>reviews</html>"
    assert call.url == "https://www.noon.com/egypt-ar/customer-reviews/some-slug/N1/?page=2&review_sort=low"
    assert call.headers["sec-fetch-mode"] == "navigate" and "x-visitor-id" not in call.headers


# ---- answers --------------------------------------------------------------------------

def test_not_found_is_final(wire):
    sess = Session([Answer(404, {"userMessage": "Page not found"})])
    wire(sess)
    with pytest.raises(fetch.NoonNotFound, match="product N00000000V not found"):
        fetch.fetch_product("ae", "en", "N00000000V")
    assert len(sess.calls) == 1


def test_bad_request_carries_the_sites_message(wire):
    sess = Session([Answer(400, {"error": "perPage: Input should be less than or equal to 100"})])
    wire(sess)
    with pytest.raises(fetch.NoonBadRequest, match="less than or equal to 100"):
        fetch.fetch_seller_reviews("ae", "en", "p-1", per_page=500)
    assert len(sess.calls) == 1


def test_access_denied_is_retried_on_a_fresh_exit_and_then_passes(wire):
    first = Session([Answer(403, text=DENIED)])
    second = Session([Answer(body={"product": {"sku": "N1"}})])
    built = wire(first, second)
    assert fetch.fetch_product("ae", "en", "N1")["product"]["sku"] == "N1"
    assert first.closed is True and len(built) == 2


def test_a_reset_connection_and_a_500_are_retried(wire):
    sessions = [Session([RuntimeError("HTTP/2 stream 1 reset by server")]), Session([Answer(500, text="oops")]),
                Session([Answer(body={"hits": []})])]
    wire(*sessions)
    assert fetch.fetch_listing("ae", "en", "search", [("q", "x")]) == {"hits": []}
    assert all(sess.closed for sess in sessions[:2])


@hosted_only
def test_the_last_try_rides_the_fallback_exit(wire, monkeypatch):
    monkeypatch.setattr(config, "NOON_FALLBACK_EXIT", "sa")
    sessions = [Session([Answer(403, text=DENIED)]), Session([Answer(403, text=DENIED)]), Session([Answer(403, text=DENIED)])]
    built = wire(*sessions)
    with pytest.raises(fetch.NoonBlocked):
        fetch.fetch_product("ae", "en", "N1")
    assert [sess.exit for sess in built] == [config.NOON_EXIT, config.NOON_EXIT, "sa"]
    assert fetch._local.fallback is False            # the flag does not leak into the next call


@hosted_only
def test_a_session_on_the_fallback_exit_is_not_kept(wire, monkeypatch):
    monkeypatch.setattr(config, "NOON_FALLBACK_EXIT", "sa")
    last = Session([Answer(body={"product": {"sku": "N1"}})])
    built = wire(Session([Answer(403, text=DENIED)]), Session([Answer(403, text=DENIED)]), last,
                 Session([Answer(body={"product": {"sku": "N2"}})]))
    assert fetch.fetch_product("ae", "en", "N1")["product"]["sku"] == "N1"       # let in on the last try, the fallback
    assert last.exit == "sa" and last.closed is True
    assert fetch.fetch_product("ae", "en", "N2")["product"]["sku"] == "N2"       # the next call starts on NOON_EXIT again
    assert [sess.exit for sess in built] == [config.NOON_EXIT, config.NOON_EXIT, "sa", config.NOON_EXIT]
    assert built[3].closed is False                                              # a session on NOON_EXIT is kept


def test_a_page_where_json_was_expected_is_a_block(wire):
    wire(Session([Answer(200, text="<html>Just a moment</html>")]), Session([Answer(200, text="<html></html>")]),
         Session([Answer(200, text="<html></html>")]))
    with pytest.raises(fetch.NoonBlocked, match="non-JSON"):
        fetch.fetch_suggestions("ae", "en", "x")


def test_the_reviews_list_call_is_tried_once(wire):
    sess = Session([Answer(403, text=DENIED)])
    built = wire(sess, Session([]))
    with pytest.raises(fetch.NoonBlocked):
        fetch.fetch_reviews_json("ae", "en", "N1", None)
    assert len(sess.calls) == 1 and len(built) == 1 and sess.closed is True


def test_unknown_seller_profile_answers_null(wire):
    # the site answers the JSON value null: it is decoded, not taken for a block
    wire(Session([SimpleNamespace(status_code=200, text="null", headers={}, json=lambda: None)]))
    assert fetch.fetch_seller_profile("ae", "en", "p-999999999") is None
