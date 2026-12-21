FROM python:3.12-slim AS model
WORKDIR /build
COPY scripts/download_model.py .
RUN python download_model.py /build/minilm

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    MINILM_DIR=/opt/minilm TRIAGE_MODEL_PATH=/app/models/triage.joblib
WORKDIR /app
COPY requirements.txt .
# gunicorn is installed here and not listed in requirements.txt, so a Vercel build never sees it.
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0
COPY --from=model /build/minilm /opt/minilm
COPY bugtracker bugtracker
COPY migrations migrations
COPY gunicorn.conf.py ./
COPY docker-entrypoint.sh /usr/local/bin/
RUN useradd --system --uid 10001 app && mkdir models && chown app models \
    && chmod 0755 /usr/local/bin/docker-entrypoint.sh
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)"]
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["gunicorn", "bugtracker:create_app()"]
