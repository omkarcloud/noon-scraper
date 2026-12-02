"""Marshmallow request schemas for every /noon/* route.

ONE param per input (never a sibling id / link pair):

    sku        a noon SKU (N70211544V) OR a noon product link
    skus       up to 200 of them, comma separated
    seller     a seller id (p-11365, 11365) OR a noon seller link
    category   a category path (electronics-and-mobiles/mobiles-and-accessories)
               OR a noon category link
    brand      a brand code (apple) OR a noon brand link
    query      a search text OR a noon search link

A noon link names its storefront (/saudi-ar/...), so a link also sets
`country` and `language` where the caller left them out; a result-page link
(search, category, brand, seller) also sets the filters and the sort its own
query carries (f[brand][]=apple, sort[by]=price, ...), each only where the
caller did not give that param. An explicit param always wins.

`country` picks the storefront (prices, sellers, stock and currency follow
it); `language` the text language. Sorts and fixed filters are the values the
site's own pages offer (refs.SORTS, refs.FULFILLMENT, ...); `filters` takes
the listing's other facets as code:value pairs, read from an answer's
`filters`.
"""
from marshmallow import ValidationError, pre_load, validate, validates_schema

from noon import refs
from schema_fields import (BaseSchema, ChoiceField, Flag, NonNegativeNumber, PageField, PageSizeField, Price,
                           QueryField, RefField, StrippedString)
from scraper_utils.schema import max_length

MAX_LISTING_PAGE = 50          # the site serves 50 pages of a category and 10 of a search; past that: an empty page
MAX_REVIEWS_PAGE = 5000        # 15 a page; a page past the end answers no reviews
MAX_SELLER_REVIEWS_PAGE = 20000
MAX_BRANDS_PAGE = 1000         # 64,999 brands at 100 a page on 2026-11-28


class ProductRefField(RefField):
    resolver = staticmethod(refs.resolve_product)


class ProductsRefField(RefField):
    resolver = staticmethod(refs.resolve_skus)


class SellerRefField(RefField):
    resolver = staticmethod(refs.resolve_seller)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class BrandRefField(RefField):
    resolver = staticmethod(refs.resolve_brand)


class BrandsRefField(RefField):
    resolver = staticmethod(refs.resolve_brands)


class FiltersField(RefField):
    resolver = staticmethod(refs.resolve_filters)


class DealField(RefField):
    resolver = staticmethod(refs.resolve_deal)


class RatingsField(StrippedString):
    """'1,2' -> [1, 2]: the star ratings to keep (1 to 5, comma separated)."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        stars = []
        for part in value.replace(" ", "").split(","):
            if part not in ("1", "2", "3", "4", "5"):
                raise ValidationError("Must be star ratings from 1 to 5, comma separated (1,2).")
            if int(part) not in stars:
                stars.append(int(part))
        stars.sort()
        return None if stars == [1, 2, 3, 4, 5] else stars


_COUNTRY_TEXT = "storefront: " + ", ".join(f"{code} ({entry['name']})" for code, entry in refs.COUNTRIES.items())


class _MarketSchema(BaseSchema):
    """`country` and `language`, with a noon link in `link_field` setting both where they were left out."""
    link_field = None          # the param that may hold a noon link
    link_path_is = None        # for a result-page link: what its path names ("category" / "brand")

    country = ChoiceField(list(refs.COUNTRIES), load_default=refs.DEFAULT_COUNTRY,
                          metadata={"description": _COUNTRY_TEXT + "; prices, sellers and currency follow it"})
    language = ChoiceField(list(refs.LANGUAGES), load_default=refs.DEFAULT_LANGUAGE,
                           metadata={"description": "text language: en or ar"})

    @pre_load
    def _read_link(self, data, **kwargs):
        data = dict(data)
        raw = data.get(self.link_field) if self.link_field else None
        if not isinstance(raw, str):
            return data
        if self.link_path_is:
            from_link = refs.listing_link_params(raw, self.link_path_is)
            if from_link is None:
                return data
            if self.link_field not in from_link:
                raise ValidationError({self.link_field: [f"This noon link names no {self.link_field}."]})
            data[self.link_field] = from_link.pop(self.link_field)
            for name, value in from_link.items():
                if name in self.fields and name not in data and value is not None:
                    data[name] = value
            return data
        country, language = refs.link_storefront(raw)
        if country:
            data.setdefault("country", country)
            data.setdefault("language", language)
        return data


class _ListingSchema(_MarketSchema):
    """What every result page takes: the page, the sort and the filters."""
    page = PageField(max_page=MAX_LISTING_PAGE, metadata={"description": "page number, 50 products a page"})
    sort = ChoiceField(list(refs.SORTS), load_default="recommended",
                       metadata={"description": "recommended, price_low, price_high, newest or rating"})
    min_price = Price(metadata={"description": "lowest price, in the storefront's currency"})
    max_price = Price(metadata={"description": "highest price, in the storefront's currency"})
    min_rating = NonNegativeNumber(validate=validate.Range(min=1, max=5),
                                   metadata={"description": "lowest product rating, 1 to 5"})
    fulfillment = ChoiceField(refs.FULFILLMENT, metadata={
        "description": "supermall (delivered within the hour), express (shipped by noon) or global (shipped from abroad)"})
    delivery = ChoiceField(refs.DELIVERY, metadata={"description": "arrives today or tomorrow"})
    deal = DealField(required=False, load_default=None, metadata={
        "description": "a deal code from an answer's `filters` (the deal_tag filter), e.g. yfs-mega"})
    price_drop = ChoiceField(refs.PRICE_DROP, metadata={
        "description": "lowest price in the last 7_days, 30_days or 365_days"})
    new_arrivals = ChoiceField(refs.NEW_ARRIVALS, metadata={
        "description": "added in the last 7_days, 30_days or 60_days"})
    filters = FiltersField(required=False, load_default=None, metadata={
        "description": "other filters of the listing as code:value pairs, comma separated "
                       "(mobile_storage:512_gb,colour_family:black); codes and values are in an answer's `filters`"})

    @validates_schema
    def _price_range(self, data, **kwargs):
        low, high = data.get("min_price"), data.get("max_price")
        if low is not None and high is not None and low > high:
            raise ValidationError("min_price is above max_price.", "min_price")


_BRANDS_TEXT = "brand codes, comma separated (apple,samsung), or a noon brand link"
_SELLER_TEXT = "seller id (p-11365) or a noon seller link"
_CATEGORY_TEXT = ("category path (electronics-and-mobiles/mobiles-and-accessories/mobiles-20905) "
                  "or a noon category link")


class ProductsSearchSchema(_ListingSchema):
    link_field, link_path_is = "query", "category"
    query = QueryField(metadata={"description": "search text, or a noon search link"})
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "search inside this category: " + _CATEGORY_TEXT})
    brand = BrandsRefField(required=False, load_default=None, metadata={"description": _BRANDS_TEXT})
    seller = SellerRefField(required=False, load_default=None, metadata={
        "description": "only this seller's offers: " + _SELLER_TEXT})


class CategoryProductsSchema(_ListingSchema):
    link_field, link_path_is = "category", "category"
    category = CategoryRefField(metadata={"description": _CATEGORY_TEXT})
    query = StrippedString(load_default=None, validate=max_length(200),
                           metadata={"description": "search text inside the category"})
    brand = BrandsRefField(required=False, load_default=None, metadata={"description": _BRANDS_TEXT})
    seller = SellerRefField(required=False, load_default=None, metadata={
        "description": "only this seller's offers: " + _SELLER_TEXT})


class BrandProductsSchema(_ListingSchema):
    link_field, link_path_is = "brand", "brand"
    brand = BrandRefField(metadata={"description": "brand code (apple) or a noon brand link"})
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "only the brand's products in this category: " + _CATEGORY_TEXT})
    query = StrippedString(load_default=None, validate=max_length(200),
                           metadata={"description": "search text inside the brand's products"})
    seller = SellerRefField(required=False, load_default=None, metadata={
        "description": "only this seller's offers: " + _SELLER_TEXT})


class SellerProductsSchema(_ListingSchema):
    link_field, link_path_is = "seller", "category"
    seller = SellerRefField(metadata={"description": _SELLER_TEXT})
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "only the seller's products in this category: " + _CATEGORY_TEXT})
    query = StrippedString(load_default=None, validate=max_length(200),
                           metadata={"description": "search text inside the seller's products"})
    brand = BrandsRefField(required=False, load_default=None, metadata={"description": _BRANDS_TEXT})


class ProductSchema(_MarketSchema):
    link_field = "sku"
    sku = ProductRefField(metadata={"description": "noon SKU (N70211544V) or a noon product link"})


class ProductsBulkSchema(_MarketSchema):
    skus = ProductsRefField(metadata={
        "description": f"noon SKUs or product links, comma separated, up to {refs.MAX_BULK_SKUS}"})


class ProductReviewsSchema(_MarketSchema):
    link_field = "sku"
    sku = ProductRefField(metadata={"description": "noon SKU (N70211544V) or a noon product link"})
    page = PageField(max_page=MAX_REVIEWS_PAGE, metadata={"description": "page number, 15 reviews a page"})
    sort = ChoiceField(refs.REVIEW_SORTS, load_default="helpful",
                       metadata={"description": "helpful, newest, highest or lowest"})
    ratings = RatingsField(load_default=None, metadata={"description": "star ratings to keep, comma separated (1,2)"})
    with_images = Flag(metadata={"description": "true: only reviews with pictures"})
    all_variants = Flag(metadata={
        "description": "false: only reviews of this exact variant; by default the reviews of every colour and size"})


class CategoriesListSchema(_MarketSchema):
    link_field = "category"
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "this category with everything under it; without it, the departments: " + _CATEGORY_TEXT})


class BrandsListSchema(_MarketSchema):
    query = StrippedString(load_default=None, validate=max_length(80),
                           metadata={"description": "part of a brand name; without it, the whole directory"})
    page = PageField(max_page=MAX_BRANDS_PAGE, metadata={"description": "page number, 100 brands a page"})


class SellerSchema(_MarketSchema):
    link_field = "seller"
    seller = SellerRefField(metadata={"description": _SELLER_TEXT})


class SellerReviewsSchema(_MarketSchema):
    link_field = "seller"
    seller = SellerRefField(metadata={"description": _SELLER_TEXT})
    page = PageField(max_page=MAX_SELLER_REVIEWS_PAGE, metadata={"description": "page number"})
    per_page = PageSizeField(default=10, max_size=100, metadata={"description": "reviews a page, up to 100"})
    sort = ChoiceField(refs.SELLER_REVIEW_SORTS, load_default="time",
                       metadata={"description": "newest, highest, lowest or helpful"})
    ratings = RatingsField(load_default=None, metadata={"description": "star ratings to keep, comma separated (1,2)"})
    review_language = ChoiceField(list(refs.LANGUAGES), metadata={
        "description": "only reviews written in en or ar"})


class SuggestionsSchema(_MarketSchema):
    query = QueryField(max_length=100, metadata={"description": "what a shopper has typed so far"})
