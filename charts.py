from pathlib import Path

import matplotlib
matplotlib.use("Agg")      # draw charts without opening a window (needed for a server)
import matplotlib.pyplot as plt
import pandas as pd


def make_charts(clean_file, chart_folder):
    data = pd.read_csv(clean_file)
    if data.empty:
        raise ValueError("No clean products to draw")
    folder = Path(chart_folder)
    folder.mkdir(parents=True, exist_ok=True)

    for site in data["source"].unique():
        rows = data[data["source"] == site]
        currency = rows["currency"].iloc[0]
        name = site.replace(" ", "_")

        # Chart 1: price distribution (how many products are in each price range)
        plt.hist(rows["price"], bins=10, edgecolor="black")
        plt.title(f"Price Distribution - {site}")
        plt.xlabel(f"Price ({currency})")
        plt.ylabel("Number of products")
        plt.tight_layout()
        plt.savefig(folder / f"price_{name}.png", dpi=100)
        plt.close()

        # Chart 2: how many products have 1, 2, 3, 4 and 5 stars
        rated = rows.dropna(subset=["rating"])
        if len(rated) > 0:
            stars = [1, 2, 3, 4, 5]
            counts = []
            for star in stars:
                counts.append((rated["rating"].round() == star).sum())
            plt.bar(stars, counts)
            plt.title(f"Rating Count - {site}")
            plt.xlabel("Stars")
            plt.ylabel("Number of products")
            plt.tight_layout()
            plt.savefig(folder / f"rating_{name}.png", dpi=100)
            plt.close()

    print(f"Charts saved in {folder}")
