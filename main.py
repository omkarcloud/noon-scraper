"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from noon import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # One product in full: price, the buy-box offer, specs, images, rating, variants and options.
    save("products_details.json", run(schemas.ProductSchema, api.product_details, sku='N70211544V'))

    # noon's own search suggestions for what a shopper has typed, each with a product image.
    save("search_suggestions.json", run(schemas.SuggestionsSchema, api.search_suggestions, query='iphone'))

    # One page of search results (50 products), the sponsored ones apart, with every filter the results offer.
    save("products_search.json", run(schemas.ProductsSearchSchema, api.products_search, query='airpods'))
