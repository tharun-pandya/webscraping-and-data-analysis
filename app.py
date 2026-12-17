import json
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from analysis import build_analysis
from main import run

BASE = Path(__file__).parent
OUTPUT = BASE / "output"
OUTPUT.mkdir(exist_ok=True)      # the folder must exist before we mount it

# The only CSV files a visitor may download. The browser sends a file name from
# this list, never a folder path, so it cannot ask for other files on the computer.
DOWNLOAD_OPTIONS = [
    {
        "key": "books_raw",
        "filename": "books_raw.csv",
        "label": "Books Raw Data",
        "description": "Original Books to Scrape data",
        "site": "Books to Scrape",
    },
    {
        "key": "croma_raw",
        "filename": "croma_raw.csv",
        "label": "Croma Raw Data",
        "description": "Original Croma data",
        "site": "Croma",
    },
    {
        "key": "combined_raw",
        "filename": "raw_products.csv",
        "label": "Combined Raw Data",
        "description": "Combined original product data from the websites selected for this run",
        "site": None,
    },
    {
        "key": "cleaned",
        "filename": "cleaned_products.csv",
        "label": "Cleaned Products",
        "description": "Preprocessed product dataset",
        "site": None,
    },
]
ALLOWED_DOWNLOADS = {option["filename"]: option for option in DOWNLOAD_OPTIONS}

# charts.py names its images "<type>_<website>.png".
CHART_TYPES = [
    ("price", "Price Distribution"),
    ("rating", "Rating Count"),
]

# 1. Create the app
app = FastAPI(title="Web Scraping and Data Analysis")

# 2. Make the output folder public, so the browser can load the chart images
app.mount("/output", StaticFiles(directory=OUTPUT), name="output")


# 3. Data that the browser must send us (Pydantic checks it automatically)
class RunRequest(BaseModel):
    choice: str                       # "1" = Books, "2" = Croma, "3" = Both
    pages: int = Field(ge=1, le=50)   # must be between 1 and 50


def latest_folder():
    """Return the newest run folder that finished successfully, or None."""
    # Folder names are date-time, so the biggest name is the newest run.
    for folder in sorted(OUTPUT.iterdir(), reverse=True):
        if not folder.is_dir():
            continue

        finished = (folder / "reports" / "results.json").exists()
        has_data = (folder / "data" / "cleaned_products.csv").exists()
        if finished and has_data:
            return folder
    return None


def build_chart_info(folder, summary):
    """Group the chart images by website so the page can show them separately."""
    chart_folder = folder / "reports" / "charts"
    charts_by_site = []

    for site_info in summary:
        site = site_info.get("site", "")
        currency = site_info.get("currency", "")
        file_site_name = site.replace(" ", "_")
        site_charts = []

        for chart_type, title in CHART_TYPES:
            image_path = chart_folder / f"{chart_type}_{file_site_name}.png"
            if image_path.exists():
                url = f"/output/{quote(folder.name)}/reports/charts/{quote(image_path.name)}"
                site_charts.append({"type": chart_type, "title": title, "url": url})

        charts_by_site.append({"site": site, "currency": currency, "charts": site_charts})

    return charts_by_site


def build_download_info(folder, sites):
    """Describe which CSV files exist for this run and how to download them."""
    downloads = []

    for option in DOWNLOAD_OPTIONS:
        file_path = folder / "data" / option["filename"]
        available = file_path.is_file()

        reason = None
        if not available:
            if option["site"] and option["site"] not in sites:
                reason = f"Not created because {option['site']} was not part of this scraping run."
            else:
                reason = "This file was not created in the latest scraping run."

        downloads.append({
            "key": option["key"],
            "filename": option["filename"],
            "label": option["label"],
            "description": option["description"],
            "available": available,
            "url": f"/api/download/{option['filename']}" if available else None,
            "reason": reason,
            "size_bytes": file_path.stat().st_size if available else None,
        })

    return downloads


# 4. Routes (URLs)

@app.get("/")
def home():
    return FileResponse(BASE / "index.html")


# "def" (not "async def") on purpose: scraping is slow, so FastAPI runs it in a
# separate thread and the server is not blocked. Playwright sync also needs this.
@app.post("/api/run")
def run_scraper(request: RunRequest):
    if request.choice not in ("1", "2", "3"):
        raise HTTPException(status_code=400, detail="Choice must be 1, 2 or 3")
    try:
        return run(request.choice, request.pages)
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@app.get("/api/download/{filename}")
def download_csv(filename: str):
    """Send one of the four CSV files from the latest successful scraping run."""
    option = ALLOWED_DOWNLOADS.get(filename)
    if option is None:
        raise HTTPException(status_code=404, detail="This file cannot be downloaded.")

    folder = latest_folder()
    if folder is None:
        raise HTTPException(status_code=404, detail="No results yet. Run the scraper first.")

    file_path = folder / "data" / option["filename"]
    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"{option['filename']} is not available for the latest scraping run.",
        )

    # FileResponse sends the file exactly as it is saved on disk, as a download.
    return FileResponse(
        path=file_path,
        media_type="text/csv; charset=utf-8",
        filename=option["filename"],
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/results")
def get_results():
    folder = latest_folder()
    if folder is None:
        raise HTTPException(status_code=404, detail="No results yet. Run the scraper first.")

    with open(folder / "reports" / "results.json", encoding="utf-8") as file:
        results = json.load(file)

    clean_path = folder / "data" / "cleaned_products.csv"
    cleaned_data = pd.read_csv(clean_path)

    # Runs saved before this upgrade do not have recommendations yet.
    # Calculate them from the cleaned CSV so those runs also work in the new page.
    if "recommendations" not in results:
        try:
            fresh_results, _ = build_analysis(cleaned_data)
            for key in ("summary", "recommendations", "top_rated", "insights", "best_deals", "missing"):
                results[key] = fresh_results[key]
        except Exception as error:
            print(f"Could not rebuild the analysis for {folder.name}: {error}")

    summary = results.get("summary", [])
    sites = [item.get("site", "") for item in summary]

    # All chart images as a flat list (kept from the old version) ...
    chart_folder = folder / "reports" / "charts"
    chart_files = sorted(chart_folder.glob("*.png")) if chart_folder.exists() else []
    results["charts"] = [
        f"/output/{quote(folder.name)}/reports/charts/{quote(chart.name)}"
        for chart in chart_files
    ]
    # ... and the same charts grouped per website for the new layout.
    results["charts_by_site"] = build_chart_info(folder, summary)

    # Download links for the CSV files that really exist in this run.
    results["downloads"] = build_download_info(folder, sites)
    cleaned_download = next(
        (item for item in results["downloads"] if item["key"] == "cleaned"),
        None,
    )
    results["csv_url"] = cleaned_download["url"] if cleaned_download and cleaned_download["available"] else None

    # Only the first 50 cleaned products are sent to the browser.
    # The CSV download always contains the complete dataset.
    products = cleaned_data.head(50)
    results["products"] = json.loads(products.to_json(orient="records"))  # NaN becomes null
    results["products_total"] = int(len(cleaned_data))
    results["products_shown"] = int(len(products))
    results["run"] = folder.name
    return results


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
