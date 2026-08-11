FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# ffmpeg: audio and video. imagemagick (+ libheif encoders for AVIF/HEIC): images.
# libreoffice: office documents, spreadsheets and presentations. pandoc: markdown. 7zip: archives.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        imagemagick \
        libheif-plugin-aomenc \
        libheif-plugin-x265 \
        libreoffice-writer \
        libreoffice-calc \
        libreoffice-impress \
        fonts-dejavu \
        pandoc \
        7zip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY . .
RUN pip install --no-cache-dir -e ".[dev]" \
    && chmod +x scripts/entrypoint.sh \
    && mkdir -p /var/lib/mediaflow/media

EXPOSE 8000
ENTRYPOINT ["scripts/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
