# ClipRush worker image: one image, two processes (API and job runner).
#   docker build -t cliprush-worker apps/worker
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# FFmpeg/FFprobe from Debian (LGPL/GPL builds; no paid codecs), plus the Inter font and
# fontconfig so burned-in captions use the same typeface as the editor preview.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-inter fontconfig \
 && fc-cache -f \
 && rm -rf /var/lib/apt/lists/*

# Unprivileged user. Temp work happens in /tmp/cliprush. Whisper models are cached in /models
# (a volume), with Piper voices in /models/piper, so models download once rather than on every start.
RUN useradd --create-home --uid 10001 worker \
 && mkdir -p /models /cache /tmp/cliprush \
 && chown worker:worker /models /cache /tmp/cliprush
WORKDIR /srv

COPY pyproject.toml ./
COPY app ./app
# [transcribe] adds faster-whisper (speech recognition) and [voice] adds Piper (text-to-speech),
# both open source on CPU. [ai] adds the Anthropic SDK for optional AI scripts (paid, off by default).
RUN pip install ".[transcribe,voice,ai]"

USER worker
ENV WORKER_TEMP_DIR=/tmp/cliprush \
    SOURCE_CACHE_DIR=/cache \
    VOICES_DIR=/models/piper \
    HF_HOME=/models
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "app.api.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000"]
