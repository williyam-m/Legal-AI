# syntax=docker/dockerfile:1
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models/hf \
    MODELS_DIR=/models \
    UPLOAD_DIR=/data/uploads

# OCR engine + Indian language packs (English, Tamil, Hindi); libgomp for speech runtimes.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-tam tesseract-ocr-hin \
        libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /data/uploads /models \
    && chown -R appuser:appuser /data /models

COPY --chown=appuser:appuser . .
RUN chmod +x /app/scripts/entrypoint.sh

USER appuser
EXPOSE 8000

ENTRYPOINT ["/app/scripts/entrypoint.sh"]
CMD ["api"]
