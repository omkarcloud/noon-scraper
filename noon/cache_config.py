"""Cache TTL per /noon/* endpoint (cache.py, keyed on the validated params).

noon reprices constantly (a product's sellers undercut each other through the
day, deals run by the hour), so anything that carries a price is kept short.
The three product endpoints that read one product answer (details, offers and
the slug the reviews page needs) share ONE cached record (api._record).
"""
from datetime import timedelta

# Result pages (search, category, brand, seller, related): prices and the ranking move through the day.
LISTING_CACHE = timedelta(minutes=30)
# One row per product, country and language: the record details, offers and reviews slice.
PRODUCT_CACHE = timedelta(minutes=30)
# The multi-SKU price call is what a price monitor polls: kept the shortest.
BULK_CACHE = timedelta(minutes=10)
# A page of reviews: new reviews arrive daily on a busy product, none for weeks on most.
REVIEWS_CACHE = timedelta(hours=6)
# The site's AI digest of a product's reviews is rewritten rarely.
REVIEW_SUMMARY_CACHE = timedelta(hours=24)
# A seller's profile figures (rating, customers in 90 days) move slowly.
SELLER_CACHE = timedelta(hours=12)
# Seller reviews: the big sellers get new ones every hour.
SELLER_REVIEWS_CACHE = timedelta(hours=3)
# The category tree changes when the site reorganises a department.
CATEGORIES_CACHE = timedelta(hours=24)
# The brand directory grows by a few brands a day.
BRANDS_CACHE = timedelta(hours=24)
# Suggestions follow what shoppers type this week.
SUGGESTIONS_CACHE = timedelta(hours=12)
