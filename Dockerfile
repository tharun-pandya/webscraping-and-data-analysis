# Official Playwright Python image includes Chromium, browser system dependencies,
# and Xvfb. Keep the Playwright Python package version in sync with the image tag.
FROM mcr.microsoft.com/playwright/python:v1.66.0-noble

WORKDIR /app

# Install the dependencies used by this project without a requirements.txt file.
RUN pip install --no-cache-dir \
    fastapi \
    uvicorn \
    pandas \
    matplotlib \
    scrapy \
    playwright==1.66.0

# Copy the FastAPI app, scrapers, analysis modules, and frontend into the image.
COPY . .

# Run Chromium in headed mode under Xvfb on the server.
ENV PYTHONUNBUFFERED=1 \
    CROMA_HEADLESS=0

# Render supplies PORT. The fallback is useful when running the container locally.
CMD ["sh", "-c", "xvfb-run -a uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000}"]
