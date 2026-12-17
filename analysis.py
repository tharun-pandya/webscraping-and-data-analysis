import json
import math
import sys
from pathlib import Path

import pandas as pd

PRODUCT_FIELDS = [
    "source",
    "product_name",
    "price",
    "currency",
    "rating",
    "reviews",
    "product_url",
]

CURRENCY_SYMBOLS = {"INR": "Rs", "GBP": "Euro", "USD": "$"}

def to_number(value):
    """Turn a value into a normal number that JSON can store, or None."""
    if value is None or pd.isna(value):
        return None

    number = float(value)
    if not math.isfinite(number):
        return None

    return round(number, 2)


def to_text(value):
    """Turn a value into clean text. Nothing becomes an empty string."""
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def money_text(amount, currency):
    """Make a price easy to read, for example 13990 and 'INR' becomes '₹13,990.00'."""
    number = f"{float(amount):,.2f}"
    symbol = CURRENCY_SYMBOLS.get(currency, "")

    if symbol:
        return f"{symbol}{number}"
    if currency:
        return f"{number} {currency}"
    return number


def console_text(text):
    """
    Some Windows consoles cannot show symbols like ₹ or £.
    Replace those symbols only for printing, so the console never crashes.
    """
    encoding = sys.stdout.encoding or "utf-8"
    return text.encode(encoding, errors="replace").decode(encoding)


def is_valid_price(value):
    """A usable price is a real number greater than 0 (NaN and Infinity are not)."""
    number = to_number(value)
    return number is not None and number > 0


def is_valid_rating(value):
    """A usable rating is a number greater than 0 and not more than 5."""
    number = to_number(value)
    return number is not None and 0 < number <= 5


def product_record(row):
    """Turn one row of product data into a small dictionary for the browser."""
    reviews_value = row.get("reviews")
    reviews = None
    if reviews_value is not None and not pd.isna(reviews_value):
        if math.isfinite(float(reviews_value)):
            reviews = int(reviews_value)

    return {
        "source": to_text(row.get("source")),
        "product_name": to_text(row.get("product_name")),
        "price": to_number(row.get("price")),
        "currency": to_text(row.get("currency")),
        "rating": to_number(row.get("rating")),
        "reviews": reviews,
        "product_url": to_text(row.get("product_url")),
    }


def prepare_rows(rows):
    """
    Clean up the rows of ONE website before we calculate anything.
    We keep only products with a name, a positive price and a web link,
    and we remove duplicate products.
    """
    rows = rows.copy()

    for column in ("source", "product_name", "currency", "product_url"):
        rows[column] = rows[column].fillna("").astype(str).str.strip()

    rows["price"] = pd.to_numeric(rows["price"], errors="coerce")
    rows["rating"] = pd.to_numeric(rows["rating"], errors="coerce")
    rows["reviews"] = pd.to_numeric(rows["reviews"], errors="coerce")

    good_product = (
        (rows["product_name"] != "")
        & rows["price"].apply(is_valid_price)
        & rows["product_url"].str.startswith(("http://", "https://"))
    )
    rows = rows[good_product]

    rows = rows.drop_duplicates(subset=["source", "product_url"])
    return rows


def rated_only(rows):
    """Return only the products that have a usable rating."""
    has_rating = rows["rating"].apply(is_valid_rating)
    return rows[has_rating]


def sort_cheapest_first(rows):
    """Lowest price first. For equal prices, the better rated product comes first."""
    return rows.sort_values(
        by=["price", "rating", "product_name"],
        ascending=[True, False, True],
        na_position="last",
        kind="mergesort",
    )


def sort_most_expensive_first(rows):
    """Highest price first. For equal prices, the better rated product comes first."""
    return rows.sort_values(
        by=["price", "rating", "product_name"],
        ascending=[False, False, True],
        na_position="last",
        kind="mergesort",
    )


def sort_best_rated_first(rows):
    """Highest rating first. For equal ratings, the cheaper product comes first."""
    return rows.sort_values(
        by=["rating", "price", "product_name"],
        ascending=[False, True, True],
        kind="mergesort",
    )

def find_cheapest(rows):
    """Return the product with the lowest price. A rating is not required."""
    if rows.empty:
        return None

    best = sort_cheapest_first(rows).iloc[0]
    return product_record(best)


def find_most_expensive(rows):
    """Return the product with the highest price. A rating is not required."""
    if rows.empty:
        return None

    best = sort_most_expensive_first(rows).iloc[0]
    return product_record(best)


def find_top_rated(rows, limit=5):
    """Return up to `limit` rated products. Best rating first, cheaper first on a tie."""
    rated = rated_only(rows)
    if rated.empty:
        return []

    ordered = sort_best_rated_first(rated).head(limit)
    return [product_record(row) for _, row in ordered.iterrows()]


def find_best_value(rows, average_price):
    """
    Pick the best product to buy for ONE website.

    Returns four things: (product, reason, method, message)
      product  - the recommended product, or None
      reason   - why it was recommended, or None
      method   - "rating_and_price" or "fallback" or None
      message  - why no recommendation could be made, or None
    """
    rated = rated_only(rows)

    if rated.empty:
        message = (
            "No products on this website have a rating, so a Best Product to Buy "
            "recommendation cannot be calculated."
        )
        return None, None, None, message

    if average_price is None:
        message = (
            "The average price could not be calculated, so a Best Product to Buy "
            "recommendation was not made."
        )
        return None, None, None, message

    currency = to_text(rated["currency"].iloc[0])

    affordable = rated[(rated["rating"] >= 4) & (rated["price"] <= average_price)]

    if not affordable.empty:
        best = sort_best_rated_first(affordable).iloc[0]
        product = product_record(best)

        reason = (
            f"Recommended because it has a high customer rating ({product['rating']}/5) "
            f"and costs {money_text(product['price'], currency)}, which is at or below the "
            f"website average price of {money_text(average_price, currency)}."
        )
        return product, reason, "rating_and_price", None

    best = sort_best_rated_first(rated).iloc[0]
    product = product_record(best)

    if best["rating"] >= 4:
        reason = (
            f"Recommended as the next best choice: no product rated 4 or more was priced at "
            f"or below the website average of {money_text(average_price, currency)}, so this "
            f"is the highest-rated product ({product['rating']}/5) at "
            f"{money_text(product['price'], currency)}."
        )
    else:
        reason = (
            f"Recommended as the next best choice: no product on this website has a rating of "
            f"4 or more, so this is the highest-rated product ({product['rating']}/5) at "
            f"{money_text(product['price'], currency)}."
        )

    return product, reason, "fallback", None


def find_best_deals(rows, average_price, limit=5):
    """Products with 4+ stars that cost no more than the website average price."""
    rated = rated_only(rows)
    if rated.empty or average_price is None:
        return rated.head(0)

    good = rated[(rated["rating"] >= 4) & (rated["price"] <= average_price)]
    return sort_best_rated_first(good).head(limit)


def build_site_recommendations(rows, summary, average_price):
    """Build all recommendation data for one website."""
    top_rated = find_top_rated(rows, limit=5)
    best_value, reason, method, message = find_best_value(rows, average_price)

    return {
        "site": summary["site"],
        "currency": summary["currency"],
        "average_price": summary["average_price"],
        "cheapest": find_cheapest(rows),
        "most_expensive": find_most_expensive(rows),
        "highest_rated": top_rated[0] if top_rated else None,
        "top_rated": top_rated,
        "best_value": best_value,
        "best_value_reason": reason,
        "best_value_method": method,
        "best_value_message": message,
    }

def build_site_insights(rows, summary, average_price, recommendation):
    """Write easy-to-understand sentences about one website."""
    site = summary["site"]
    currency = summary["currency"]
    rated = rated_only(rows)
    lines = []

    cheapest = recommendation["cheapest"]
    if cheapest:
        lines.append(
            f"{site}: the cheapest product is '{cheapest['product_name']}' at "
            f"{money_text(cheapest['price'], currency)}."
        )

    expensive = recommendation["most_expensive"]
    if expensive:
        lines.append(
            f"{site}: the most expensive product is '{expensive['product_name']}' at "
            f"{money_text(expensive['price'], currency)}."
        )

    highest = recommendation["highest_rated"]
    if highest:
        rating_text = f"{highest['rating']}/5"
        if highest["reviews"] is not None:
            review_word = "review" if highest["reviews"] == 1 else "reviews"
            rating_text += f" from {highest['reviews']} {review_word}"
        lines.append(
            f"{site}: the highest-rated product is '{highest['product_name']}' with "
            f"{rating_text} at {money_text(highest['price'], currency)}."
        )
    else:
        lines.append(f"{site}: no product has a rating, so there is no highest-rated product.")

    total = len(rows)
    unrated = total - len(rated)
    if unrated > 0:
        lines.append(
            f"{site}: {unrated} of {total} products have no rating. They are not included in "
            "rating-based rankings, but they are still checked for cheapest and most expensive."
        )

    if len(rated) > 0:
        four_or_more = int((rated["rating"] >= 4).sum())
        lines.append(
            f"{site}: {four_or_more} of the {len(rated)} rated products have a rating of 4 or more."
        )

    good_deals = rated[(rated["rating"] >= 4) & (rated["price"] <= average_price)]
    lines.append(
        f"{site}: {len(good_deals)} products are affordable and highly rated "
        f"(rating 4 or more and price at or below the website average of "
        f"{money_text(average_price, currency)})."
    )

    lines.append(
        f"{site}: the average price is {money_text(average_price, currency)} "
        f"(lowest {money_text(summary['min_price'], currency)}, "
        f"highest {money_text(summary['max_price'], currency)})."
    )

    best_value = recommendation["best_value"]
    if best_value:
        lines.append(
            f"{site}: the best product to buy is '{best_value['product_name']}' "
            f"({best_value['rating']}/5, {money_text(best_value['price'], currency)}). "
            f"{recommendation['best_value_reason']}"
        )
    else:
        lines.append(f"{site}: {recommendation['best_value_message']}")

    # Existing question: does a higher price mean a better rating?
    if len(rated) > 1:
        link = rated["price"].corr(rated["rating"])
    else:
        link = float("nan")

    if pd.isna(link):
        lines.append(f"{site}: not enough rating data to compare price and rating.")
    elif link > 0.3:
        lines.append(f"{site}: costly products usually have better ratings.")
    elif link < -0.3:
        lines.append(f"{site}: costly products usually have worse ratings.")
    else:
        lines.append(
            f"{site}: price and rating are not related, so a high price does not mean better quality."
        )

    return lines


def build_analysis(data):
    """
    Do all calculations for the dashboard.

    Returns two things:
      1. results          - a dictionary that is safe to send to the browser as JSON
      2. best_deals_frame - the full rows of the best deals, used for best_deals.csv
    """
    data = data.copy()

    for column in ("source", "product_name", "currency", "product_url"):
        if column not in data.columns:
            data[column] = ""
    for column in ("price", "rating", "reviews"):
        if column not in data.columns:
            data[column] = None

    for column in ("source", "product_name", "currency", "product_url"):
        data[column] = data[column].fillna("").astype(str).str.strip()

    data["price"] = pd.to_numeric(data["price"], errors="coerce")
    data["rating"] = pd.to_numeric(data["rating"], errors="coerce")
    data["reviews"] = pd.to_numeric(data["reviews"], errors="coerce")

    missing = data.isna().sum()

    summary = []
    recommendations = []
    top_rated = []
    insights = []
    deal_frames = []

    for site in data["source"].unique():
        site_rows = data[data["source"] == site]
        rows = prepare_rows(site_rows)
        if rows.empty:
            continue

        site = to_text(rows["source"].iloc[0])
        if not site:
            continue

        currency = next((value for value in rows["currency"] if value), "Unknown")
        rows["currency"] = rows["currency"].replace("", currency)

        average_price = float(rows["price"].mean())
        rated = rated_only(rows)

        site_summary = {
            "site": site,
            "currency": currency,
            "total": int(len(rows)),
            "average_price": to_number(average_price),
            "min_price": to_number(rows["price"].min()),
            "max_price": to_number(rows["price"].max()),
            "average_rating": to_number(rated["rating"].mean()) if len(rated) else None,
            "rated_products": int(len(rated)),
        }
        summary.append(site_summary)

        recommendation = build_site_recommendations(rows, site_summary, average_price)
        recommendations.append(recommendation)
        top_rated.extend(recommendation["top_rated"])
        insights.extend(build_site_insights(rows, site_summary, average_price, recommendation))

        deals = find_best_deals(rows, average_price)
        if not deals.empty:
            deal_frames.append(deals)

    if deal_frames:
        best_deals_frame = pd.concat(deal_frames, ignore_index=True)
    else:
        best_deals_frame = data.head(0).copy()

    best_deals = [product_record(row) for _, row in best_deals_frame.iterrows()]

    results = {
        "summary": summary,
        "recommendations": recommendations,
        "top_rated": top_rated,
        "insights": insights,
        "best_deals": best_deals,
        "missing": {column: int(count) for column, count in missing.items() if count > 0},
    }
    return results, best_deals_frame


def analyze_data(clean_file, report_folder):
    """Read the cleaned CSV, do all calculations, and save the report files."""
    data = pd.read_csv(clean_file)
    if data.empty:
        raise ValueError("No clean products to analyze")

    results, best_deals_frame = build_analysis(data)

    folder = Path(report_folder)
    folder.mkdir(parents=True, exist_ok=True)

    best_deals_frame.to_csv(folder / "best_deals.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(results["summary"]).to_csv(folder / "summary.csv", index=False)

    missing = data.isna().sum()
    missing.to_csv(folder / "missing_values.csv", header=["missing_count"], index_label="column")

    with open(folder / "results.json", "w", encoding="utf-8") as file:
        json.dump(results, file, indent=2, allow_nan=False)

    print("\nInsights:")
    for line in results["insights"]:
        print("-", console_text(line))
    return results
