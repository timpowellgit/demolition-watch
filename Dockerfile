FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DW_DATA_DIR=/data

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY demolition_watch ./demolition_watch
COPY scripts ./scripts

RUN useradd --system --uid 10001 app \
 && mkdir -p /data \
 && chown -R app:app /data /app

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

# Migrations run as the owner connection, then the app serves as the
# least-privilege role. Both URLs come from the environment.
CMD ["sh", "-c", "python -m demolition_watch db init && python -m demolition_watch serve --host 0.0.0.0 --port 8000"]
