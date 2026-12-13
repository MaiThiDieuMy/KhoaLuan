FROM python:3.12-slim

WORKDIR /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY backend /app/backend
COPY configs /app/configs
COPY artifacts/weather/model_spec.json /app/artifacts/weather/model_spec.json
COPY artifacts/weather/checksums.json /app/artifacts/weather/checksums.json
COPY artifacts/weather/experiment_report.md /app/artifacts/weather/experiment_report.md
# Backend does not load model binaries, but Admin status needs the signed V14
# metadata at the same path declared by the active release manifest.
COPY data/weather/candidate_artifacts/runtime_releases/weather-mos-v14-c9269f2b7d46/candidate_spec.json /app/data/weather/candidate_artifacts/runtime_releases/weather-mos-v14-c9269f2b7d46/candidate_spec.json
COPY data/weather/geography /app/data/weather/geography
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --create-home app \
    && mkdir -p /app/.runtime /home/app/.cache/huggingface \
    && chown -R app:app /app/.runtime /home/app/.cache
ENV PYTHONPATH=/app/backend \
    HF_HOME=/home/app/.cache/huggingface \
    PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
# Migrations are a one-shot deployment concern. Compose overrides this command
# for the single-node developer stack; Kubernetes runs the dedicated Job.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
