import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from analysis import analyze_data
from charts import make_charts
from cleaning import clean_data

BASE = Path(__file__).parent


def run(choice, pages):
    # every run gets its own folder named with date and time
    output = BASE / "output" / datetime.now().strftime("%Y%m%d_%H%M%S")
    data_folder = output / "data"
    data_folder.mkdir(parents=True)
    raw_files = []

    if choice in ("1", "3"):
        books_file = data_folder / "books_raw.csv"
        print("\n\nStarting Scrapy...")
        subprocess.run([sys.executable, "-m", "scrapy", "runspider", str(BASE / "scrapy_books.py"),
                        "-a", f"pages={pages}", "-O", str(books_file)], check=True)
        raw_files.append(books_file)

    if choice in ("2", "3"):
        from playwright_croma import scrape_croma
        croma_file = data_folder / "croma_raw.csv"
        print("\n\nStarting Playwright...")
        scrape_croma(pages, croma_file)
        raw_files.append(croma_file)

    frames = [pd.read_csv(f, dtype=str, keep_default_na=False) for f in raw_files]
    raw = pd.concat(frames, ignore_index=True)
    raw_file = data_folder / "raw_products.csv"
    raw.to_csv(raw_file, index=False, encoding="utf-8-sig")
    print(f"\nRaw records: {len(raw)}")

    clean_file = data_folder / "cleaned_products.csv"
    cleaned = clean_data(raw_file, clean_file)

    # Charts are drawn first and the analysis report is written last.
    # This way results.json only exists when the whole run has finished,
    # so the dashboard never shows a half-finished scraping run.
    make_charts(clean_file, output / "reports" / "charts")
    analyze_data(clean_file, output / "reports")
    print(f"\nDone! Open this folder: {output}")

    # FastAPI sends this dictionary to the browser as JSON
    return {"folder": output.name, "raw_rows": len(raw), "clean_rows": len(cleaned)}


# This part is only for the terminal version: python main.py
def main():
    print("WEB SCRAPING AND DATA ANALYSIS")
    print("1. Books to Scrape  (Scrapy, static site)")
    print("2. Croma            (Playwright, dynamic site)")
    print("3. Both")
    print("0. Exit")
    choice = input("Choose: ").strip()
    if choice == "0":
        return
    if choice not in ("1", "2", "3"):
        print("Wrong option")
        return

    try:
        pages = int(input("How many pages (1-50): "))
        if not 1 <= pages <= 50:
            print("Pages must be between 1 and 50")
            return
        run(choice, pages)
    except Exception as error:
        print(f"Stopped: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
