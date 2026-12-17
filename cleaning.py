import re
from pathlib import Path

import pandas as pd

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def clean_price(text):
    number = re.sub(r"[^\d.]", "", text)      # \d means decimal values only
    try:
        return float(number)
    except ValueError:
        return None


def clean_rating(text): # converting rating into number
    text = text.strip().lower()
    if text in WORDS:
        return WORDS[text]
    try:
        value = float(text)
    except ValueError:
        return None
    return value if 0 <= value <= 5 else None


def clean_reviews(text):
    # "(1,234)" -> 1234
    number = re.sub(r"\D", "", text)          # \D = anything that is not a digit
    return int(number) if number else None


def clean_data(raw_file, clean_file):
    data = pd.read_csv(raw_file, dtype=str, keep_default_na=False)
    raw_count = len(data)

    data["product_name"] = data["product_name"].str.strip()
    data["category"] = data["category"].replace("", "Unknown")
    data["price"] = pd.to_numeric(data["price"].apply(clean_price), errors="coerce")
    data["rating"] = pd.to_numeric(data["rating"].apply(clean_rating), errors="coerce")
    data["reviews"] = pd.to_numeric(data["reviews"].apply(clean_reviews), errors="coerce")

    good = (data["product_name"] != "") & data["price"].notna() & data["product_url"].str.startswith("http")
    data = data[good]
    valid_count = len(data)

    data = data.drop_duplicates(subset=["source", "product_url"])

    Path(clean_file).parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(clean_file, index=False, encoding="utf-8-sig")

    print(f"Raw rows: {raw_count} | Bad rows removed: {raw_count - valid_count} | "
          f"Duplicates removed: {valid_count - len(data)} | Final rows: {len(data)}")
    return data


