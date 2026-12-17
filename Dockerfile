FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai \
    HOMELEDGER_ENV=production \
    HOMELEDGER_DEMO_MODE=0 \
    HOMELEDGER_SEED_DEMO=0 \
    HOMELEDGER_DATA_DIR=/data \
    HOMELEDGER_DB=/data/home_ledger.db

WORKDIR /app

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system ledger && useradd --system --gid ledger --home /app ledger \
    && mkdir -p /data && chown -R ledger:ledger /data

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY deploy/backup_sqlite.py ./deploy/backup_sqlite.py

USER ledger
EXPOSE 8000
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"

# SQLite 部署只能单 worker；扩容前请先迁移到 PostgreSQL。
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips=*"]
