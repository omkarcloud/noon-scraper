# 🚀 Noon Scraper

Noon Scraper is a **free and open-source** scraper that gets you **unlimited** detailed noon.com data for free.

## ✨ What Can I Get?

- 🛒 **Full details of 60M+ products** — price, every seller's offer, specs, images, rating, variants, delivery and coupons
- ⭐ **Every review, with the star breakdown** — 4,216 written reviews on the iPhone 17 Pro Max alone: rating, text, photos, helpful votes and noon's AI summary
- 🏪 **The sellers behind every offer** — profile, rating, customers in the last 90 days, full catalog and 135,327 reviews of noon's own store
- 🗂️ **Search and browse 7 storefronts** — UAE, Saudi Arabia, Egypt, Kuwait, Qatar, Bahrain and Oman: 6,480 categories, 64,999 brands, every filter and sort, in English or Arabic

## 🛒 Example: A Full Noon Product

```json
{
  "sku": "N70211544V",
  "name": "iPhone 17 Pro Max 256 GB Silver 5G (E-sim only) - Middle East Version",
  "link": "https://www.noon.com/uae-en/iphone-17-pro-max-256-gb-silver-5g-e-sim-only-middle-east-version/N70211544V/p/",
  "brand": "Apple",
  "category_path": "electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/smartphones",
  "description": "The innovative design for iPhone 17 Pro Max delivers exceptional durability, breakthrough battery life and unlocks the extraordinary power of the A19 Pro chip…",
  "specifications": [
    { "name": "SIM Count", "code": "sim_count", "value": "Dual SIM" },
    { "name": "Secondary Camera Resolution", "code": "secondary_camera_resolution", "value": "18 MP" }
  ],
  "images": ["https://f.nooncdn.com/p/pzsku/Z4C9C7741BAB2EC64D3F7Z/45/_/1779095234/747f6105-3427-46c3-9636-fc776f031f11.jpg"],
  "rating": 4.5,
  "ratings_count": 40815,
  "price": 4693,
  "original_price": 5099,
  "discount_percent": 8,
  "currency": "AED",
  "offers_count": 5,
  "buy_box": {
    "seller": { "id": "p-75228", "name": "DEALSTORE GENERAL", "rating": 4.8, "positive_ratings_percent": 98 },
    "delivery": { "estimate": "Get it by 10 Dec", "estimated_date": "2026-12-10" },
    "warranty": { "code": "12_month_brand", "text": "1 year manufacturer warranty" },
    "coupons": [{ "code": "RAK50", "title": "Extra 15% off" }]
  },
  "ai_overview": [{ "title": "5088mAh Battery", "description": "This power cell supports up to 39hr of video playback." }],
  "newer_model": { "sku": "N70432346V", "name": "iPhone 18 Pro Max 256 GB (eSIM only) Silver 5G - Middle East Version" }
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Noon Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/noon-scraper
cd noon-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

noon sits behind Akamai, which only lets in home internet connections from the UAE, Saudi Arabia and Egypt. Anywhere else, set `NOON_PROXY=http://user:pass@host:port` to a residential proxy in the UAE and keep going. No browser needed: every request is plain HTTP.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/products/details?sku=N70211544V"
```

```json
{
  "sku": "N70211544V",
  "name": "iPhone 17 Pro Max 256 GB Silver 5G (E-sim only) - Middle East Version",
  "link": "https://www.noon.com/uae-en/iphone-17-pro-max-256-gb-silver-5g-e-sim-only-middle-east-version/N70211544V/p/",
  "country": "ae",
  "brand": "Apple",
  "category_path": "electronics-and-mobiles/mobiles-and-accessories/mobiles-20905/smartphones",
  "rating": 4.5,
  "ratings_count": 40815,
  "price": 4693,
  "original_price": 5099,
  "discount_percent": 8,
  "currency": "AED",
  "is_available": true,
  "offers_count": 5,
  "lowest_price": 4693,
  "highest_price": 4900,
  "pickup_note": "Free delivery on Locker/Pickup"
}
```

All 14 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

14 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Product Details | `/products/details` | The whole product in one call: offers, specs, images, rating |
| Search Suggestions | `/search/suggestions` | noon's own suggestions as a shopper types |
| Search Products | `/products/search` | 50 products a page with every filter and sort |
| Product Offers | `/products/offers` | Every seller's price, stock, delivery and warranty |
| Product Reviews | `/products/reviews` | Every review with photos, star breakdown and AI summary |
| Bulk Products | `/products/bulk` | Up to 200 products in one call |
| Related Products | `/products/related` | What noon recommends next to a product |
| Seller Details / Products / Reviews | `/sellers/details`, `/sellers/products`, `/sellers/reviews` | A seller's profile, full catalog and every review |
| Categories / Category Products | `/categories/list`, `/categories/products` | 6,480 categories and every product in each |
| Brands / Brand Products | `/brands/list`, `/brands/products` | 64,999 brands and every product of each |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/noon-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=noon-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/noon-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=noon-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://noon-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/products/details",
    params={"sku": "N70211544V"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Noon Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/noon-scraper-github-whatsapp)

[![Ask Us by Email about Noon Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Noon%20Scraper%20API&body=I%20need%20help%20using%20the%20Noon%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/noon-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/noon-scraper)
