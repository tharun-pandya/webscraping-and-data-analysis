import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from playwright.sync_api import sync_playwright

URL = "https://www.croma.com/audio-video/c/292"
CATEGORY = "Audio Video"

CARD = "li.product-item"
NAME = "h3.product-title a"
PRICE = "[data-testid='new-price']"          # selling price (not the old MRP)
FALLBACK_PRICE = "span.amount"
RATING = "span.rating-text"                  # for example "4.7"
REVIEWS = "span.rating-text + span"          # for example "(25)"
VIEW_MORE = "button.btn-viewmore"

# False = you can SEE the browser, which is the normal way to use this project.
# The environment variables are optional and only make automatic testing easier.
HEADLESS = os.environ.get("CROMA_HEADLESS", "0") == "1"
CHANNEL = os.environ.get("CROMA_CHANNEL") or None

# Headless browsers put the word "HeadlessChrome" in their user agent, and
# Croma blocks that. This normal desktop user agent is only used in headless mode.
REAL_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def get_text(card, selector):
    element = card.locator(selector).first
    if element.count() == 0:
        return ""
    return element.inner_text().strip()


def wait_for_more_products(page, previous_count, timeout_ms=15000):
    """Wait until clicking 'View More' has added new product cards."""
    try:
        page.wait_for_function(
            "(count) => document.querySelectorAll('li.product-item').length > count",
            arg=previous_count,
            timeout=timeout_ms,
        )
        return True
    except Exception:
        return False


def scrape_croma(pages=3, output="croma_raw.csv"):
    records = []

    with sync_playwright() as p:
        launch_options = {"headless": HEADLESS}
        if CHANNEL:
            launch_options["channel"] = CHANNEL

        browser = p.chromium.launch(**launch_options)

        if HEADLESS:
            context = browser.new_context(
                user_agent=REAL_USER_AGENT,
                locale="en-IN",
                viewport={"width": 1366, "height": 900},
            )
            page = context.new_page()
        else:
            page = browser.new_page()

        page.goto(URL, wait_until="domcontentloaded", timeout=60000)

        try:
            page.locator(CARD).first.wait_for(timeout=30000)
        except Exception:
            page.screenshot(path="croma_debug.png")
            browser.close()
            raise RuntimeError("No products found. Look at croma_debug.png and check CARD selector.")

        for round_number in range(1, pages + 1):
            page.mouse.wheel(0, 20000)
            page.wait_for_timeout(2000)

            # "View More" loads the next page of products.
            if round_number == pages:
                break

            button = page.locator(VIEW_MORE)
            if button.count() == 0:
                break

            count_before = page.locator(CARD).count()

            # A location popup can cover the button and block a normal click.
            # A JavaScript click still works when the button is behind that popup.
            button.first.evaluate("element => element.click()")

            if not wait_for_more_products(page, count_before):
                break

            print(f"Round {round_number} done, cards on page: {page.locator(CARD).count()}")

        for card in page.locator(CARD).all():
            link = card.locator(NAME).first.get_attribute("href") or ""
            if link.startswith("/"):
                link = "https://www.croma.com" + link

            price = get_text(card, PRICE) or get_text(card, FALLBACK_PRICE)

            records.append({
                "source": "Croma",
                "product_name": get_text(card, NAME),
                "price": price,
                "currency": "INR",
                "category": CATEGORY,
                "rating": get_text(card, RATING),
                "reviews": get_text(card, REVIEWS),
                "product_url": link,
                "scraped_at": datetime.now().isoformat(timespec="seconds"),
            })

        browser.close()

    if not records:
        raise RuntimeError("No products collected")
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(records).to_csv(output, index=False, encoding="utf-8-sig")
    print(f"Saved {len(records)} products to {output}")
