# ClipRush worker image: one image, two processes (API and job runner).
#   docker build -t cliprush-worker apps/worker
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# FFmpeg/FFprobe from Debian (LGPL/GPL builds; no paid codecs).
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

# Unprivileged user; temp work happens in /tmp/cliprush.
RUN useradd --create-home --uid 10001 worker
WORKDIR /srv

COPY pyproject.toml ./
COPY app ./app
RUN pip install .

USER worker
ENV WORKER_TEMP_DIR=/tmp/cliprush
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "app.api.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000"]
