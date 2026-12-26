FROM python:3.12-slim
WORKDIR /app
COPY requirements-service.txt ./
RUN pip install --no-cache-dir -r requirements-service.txt
COPY public_service.py tier_collection.py tft_stats.py recordings.py review_archive.py session_store.py meta_research.py recognition_stats.py beta_stats.py game_lifecycle.py cloud_coach.py catalog.py armory.py catalog.json armory.json ./
COPY docs/ ./docs/
ENV PYTHONUNBUFFERED=1 \
    TFT_SERVICE_DATA_DIR=/data \
    TFT_REVIEW_CATALOG_CACHE=/data/catalog.local.json
CMD ["python", "-m", "public_service"]
