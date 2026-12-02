"""Configuration for the Noon Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT         port the API listens on (default 8000)
    NOON_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                 (default: none, requests go out from your own connection).
                 noon answers home internet connections in the UAE, Saudi Arabia
                 and Egypt: run it from one of those countries, or set a
                 residential proxy in the UAE here.
    CACHE        0 fetches anew on every call (default 1: an answer is kept in memory for
                 a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

NOON_PROXY = os.environ.get("NOON_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
NOON_EXIT = NOON_PROXY      # the exit every session leaves through: your proxy, or direct
NOON_FALLBACK_EXIT = None
RETRY_BACKOFF = 2
# The x-visitor-id every call carries. noon sorts visitors into test groups by this id, and the group
# decides the ranking, the total and the page size a call is given: one fixed id keeps page 2 in step
# with page 1. Any UUID works; it is not a key and needs no rotation.
NOON_VISITOR_ID = "072c4986-cf12-41fb-94dd-45a5d49aecbb"
