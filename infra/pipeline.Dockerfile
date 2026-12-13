FROM python:3.13-slim

WORKDIR /app
COPY backend/requirements.txt /backend/requirements.txt
COPY pipelines/requirements.txt /tmp/pipeline-requirements.txt
RUN pip install --no-cache-dir -r /tmp/pipeline-requirements.txt
# The Python eccodes bindings deliberately use the native ecCodes shared
# library.  Keep it in the worker image so a real GRIB cannot fail after it
# has already been fetched and persisted to MinIO.
RUN apt-get update && apt-get install -y --no-install-recommends libeccodes0 \
    && rm -rf /var/lib/apt/lists/*
COPY backend /app/backend
COPY pipelines /app/pipelines
COPY artifacts /app/artifacts
COPY configs /app/configs
COPY data/weather/geography /app/data/weather/geography
# The active V14 release is an immutable local artifact (large model payloads
# remain git-ignored).  A production build must fail instead of silently
# falling back when the signed runtime package is absent.
COPY data/weather/candidate_artifacts/runtime_releases/weather-mos-v14-c9269f2b7d46 /app/data/weather/candidate_artifacts/runtime_releases/weather-mos-v14-c9269f2b7d46
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --create-home app \
    && mkdir -p /app/.runtime /home/app/.cache/huggingface \
    && chown -R app:app /app/.runtime /home/app/.cache
ENV PYTHONPATH=/app/backend:/app HOME=/home/app PYTHONDONTWRITEBYTECODE=1
USER app
CMD ["sh", "-c", "sleep infinity"]
