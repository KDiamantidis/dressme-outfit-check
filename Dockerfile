# Small single-stage image. All deps are pure wheels (no compiler needed).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000 \
    DB_PATH=/data/dressme.sqlite3 \
    TRUSTED_PROXY_HOPS=1

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Non-root user. /data holds the SQLite file: mount a volume here to keep it
# between deploys (if it is lost, the cache is simply rebuilt).
RUN useradd --system --uid 10001 --no-create-home app \
    && mkdir -p /data && chown app:app /data

COPY app/ ./app/
COPY static/ ./static/
COPY data/ ./data/
COPY style_guide.md ./
COPY scripts/ ./scripts/

# The wardrobe photos/thumbs may be written at runtime, so the app user owns data/.
RUN chown -R app:app /srv/data

USER app
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os,urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT','8000'), timeout=4); sys.exit(0)" || exit 1

# 1 worker on purpose: sessions are kept in memory.
# No --proxy-headers: app/main.py reads X-Forwarded-For itself (TRUSTED_PROXY_HOPS).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
