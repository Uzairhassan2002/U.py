"""
AliExpress Affiliate -> Pinterest Auto-Poster Bot
--------------------------------------------------
Ye bot AliExpress affiliate API se products fetch karta hai
aur unhein automatically Pinterest par Pin bana kar upload karta hai.

Yeh script ek "web service" ke tor par chalta hai taake free cloud
hosting (Render.com jaisi) par 24/7 deploy ho sake, aur har X ghante
baad khud check kare.

ZAROORI: Neeche CONFIG section mein apni details bharein.
"""

import os
import time
import hashlib
import requests
from flask import Flask
import threading

app = Flask(__name__)

# ======================= CONFIG =======================
# Ye saari values environment variables se aayengi (cloud dashboard mein set hongi)
ALIEXPRESS_APP_KEY = os.environ.get("ALIEXPRESS_APP_KEY", "")
ALIEXPRESS_APP_SECRET = os.environ.get("ALIEXPRESS_APP_SECRET", "")
ALIEXPRESS_TRACKING_ID = os.environ.get("ALIEXPRESS_TRACKING_ID", "")

PINTEREST_ACCESS_TOKEN = os.environ.get("PINTEREST_ACCESS_TOKEN", "")
PINTEREST_BOARD_ID = os.environ.get("PINTEREST_BOARD_ID", "")

# Kitni dair baad naye products check karne hain (seconds mein). 21600 = 6 ghante
CHECK_INTERVAL_SECONDS = int(os.environ.get("CHECK_INTERVAL_SECONDS", 21600))

# Kis keyword/category ke products dhoondne hain
SEARCH_KEYWORDS = os.environ.get("SEARCH_KEYWORDS", "gadgets")

# Kitne products har baar fetch karne hain
PRODUCTS_PER_RUN = int(os.environ.get("PRODUCTS_PER_RUN", 5))

# Already-posted products ki tracking (simple file-based, taake dubara post na ho)
POSTED_LOG_FILE = "posted_products.txt"
# ========================================================


def load_posted_ids():
    if not os.path.exists(POSTED_LOG_FILE):
        return set()
    with open(POSTED_LOG_FILE, "r") as f:
        return set(line.strip() for line in f if line.strip())


def save_posted_id(product_id):
    with open(POSTED_LOG_FILE, "a") as f:
        f.write(f"{product_id}\n")


def generate_signature(params, app_secret):
    """AliExpress API requires an MD5 signature of sorted params."""
    sorted_params = sorted(params.items())
    base_string = app_secret + "".join(f"{k}{v}" for k, v in sorted_params) + app_secret
    return hashlib.md5(base_string.encode("utf-8")).hexdigest().upper()


def fetch_aliexpress_products():
    """
    AliExpress Affiliate API se products fetch karta hai.
    API doc: https://developers.aliexpress.com/en/doc.htm (Affiliate API)
    Method used: aliexpress.affiliate.product.query
    """
    if not (ALIEXPRESS_APP_KEY and ALIEXPRESS_APP_SECRET and ALIEXPRESS_TRACKING_ID):
        print("[ERROR] AliExpress credentials missing. Set env vars first.")
        return []

    url = "https://api-sg.aliexpress.com/sync"
    params = {
        "app_key": ALIEXPRESS_APP_KEY,
        "method": "aliexpress.affiliate.product.query",
        "sign_method": "md5",
        "timestamp": str(int(time.time() * 1000)),
        "keywords": SEARCH_KEYWORDS,
        "page_size": str(PRODUCTS_PER_RUN),
        "tracking_id": ALIEXPRESS_TRACKING_ID,
        "target_currency": "USD",
        "target_language": "EN",
        "format": "json",
        "v": "2.0",
    }
    params["sign"] = generate_signature(params, ALIEXPRESS_APP_SECRET)

    try:
        resp = requests.get(url, params=params, timeout=30)
        data = resp.json()
        # Response structure per AliExpress docs
        result = (
            data.get("aliexpress_affiliate_product_query_response", {})
            .get("resp_result", {})
            .get("result", {})
            .get("products", {})
            .get("product", [])
        )
        return result
    except Exception as e:
        print(f"[ERROR] Failed to fetch AliExpress products: {e}")
        return []


def create_pinterest_pin(title, description, image_url, link):
    """
    Pinterest API v5 se ek Pin create karta hai.
    Doc: https://developers.pinterest.com/docs/api/v5/#operation/pins/create
    """
    if not (PINTEREST_ACCESS_TOKEN and PINTEREST_BOARD_ID):
        print("[ERROR] Pinterest credentials missing. Set env vars first.")
        return False

    url = "https://api.pinterest.com/v5/pins"
    headers = {
        "Authorization": f"Bearer {PINTEREST_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "board_id": PINTEREST_BOARD_ID,
        "title": title[:100],
        "description": description[:500],
        "link": link,
        "media_source": {
            "source_type": "image_url",
            "url": image_url,
        },
    }

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        if resp.status_code in (200, 201):
            print(f"[OK] Pin created: {title}")
            return True
        else:
            print(f"[ERROR] Pinterest API error {resp.status_code}: {resp.text}")
            return False
    except Exception as e:
        print(f"[ERROR] Failed to create Pinterest pin: {e}")
        return False


def run_once():
    print("[INFO] Checking for new products...")
    posted_ids = load_posted_ids()
    products = fetch_aliexpress_products()

    if not products:
        print("[INFO] No products fetched this run.")
        return

    for product in products:
        product_id = str(product.get("product_id", ""))
        if not product_id or product_id in posted_ids:
            continue

        title = product.get("product_title", "Check this out!")
        image_url = product.get("product_main_image_url", "")
        affiliate_link = product.get("promotion_link", product.get("product_detail_url", ""))
        price = product.get("target_sale_price", "")

        description = f"{title} - Only ${price}! Shop now."

        if image_url and affiliate_link:
            success = create_pinterest_pin(title, description, image_url, affiliate_link)
            if success:
                save_posted_id(product_id)
                time.sleep(5)  # Pinterest rate limits se bachne ke liye chhota gap


def background_loop():
    while True:
        try:
            run_once()
        except Exception as e:
            print(f"[ERROR] Unexpected error in loop: {e}")
        time.sleep(CHECK_INTERVAL_SECONDS)


@app.route("/")
def health_check():
    return "Bot is running. Check logs for activity."


@app.route("/run-now")
def run_now():
    """Manual trigger endpoint - browser se hit kar ke turant run karwa saktay hain."""
    threading.Thread(target=run_once).start()
    return "Triggered a manual run. Check logs."


if __name__ == "__main__":
    # Background thread jo periodically products check karta rahega
    t = threading.Thread(target=background_loop, daemon=True)
    t.start()

    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
