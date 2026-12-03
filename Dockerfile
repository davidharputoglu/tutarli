# Tutarlı — image Docker multi-architecture
#   linux/amd64 (PC, serveur) · linux/arm64 (Raspberry Pi 3/4/5 en 64 bits) · linux/arm/v7 (Raspberry Pi 3 en 32 bits)
#
#   docker build -t tutarli .
#   docker run -d --name tutarli -p 8470:8470 -v vdf-data:/data tutarli
#   édition privée :  docker build --build-arg EDITION=prive -t <nom> .

# ---- interface web (compilée une fois, sur la machine qui construit l'image)
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS ui
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY backend/vdf/locales /src/backend/vdf/locales
RUN npm run build

# ---- application
FROM python:3.15-slim-bookworm
ARG TARGETARCH
ARG TARGETVARIANT
ARG EDITION=public
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VDF_HOST=0.0.0.0 \
    VDF_PORT=8470 \
    VDF_DATA_DIR=/data \
    VDF_NO_BROWSER=1 \
    VDF_EDITION=$EDITION

# Moteur OCR + langues de base (français, turc, anglais, orientation). Les autres langues se téléchargent
# depuis l'application (Paramètres → OCR) et sont gardées dans le volume /data.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-osd tesseract-ocr-fra tesseract-ocr-tur tesseract-ocr-eng poppler-utils \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt .
# ARM 32 bits (Raspberry Pi 3) : paquets précompilés de piwheels.org
RUN if [ "$TARGETARCH" = "arm" ]; then export PIP_EXTRA_INDEX_URL=https://www.piwheels.org/simple; fi \
 && pip install --no-cache-dir -r requirements.txt

COPY backend/vdf ./vdf
COPY --from=ui /src/backend/vdf/static ./vdf/static
COPY LICENSE /app/LICENSE
RUN echo "$EDITION" > vdf/editions/default.txt

LABEL org.opencontainers.image.title="Tutarlı" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/davidharputoglu/tutarli" \
      org.opencontainers.image.authors="David HARPUTOGLU <kasparof57@gmail.com>"

# dossier surveillé (facultatif) : monter un dossier de l'hôte sur /surveillance et définir VDF_WATCH_DIR=/surveillance
RUN mkdir -p /surveillance
VOLUME ["/data"]
EXPOSE 8470
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('VDF_PORT','8470')+'/api/info',timeout=4)" || exit 1
CMD ["python", "-m", "vdf", "--no-browser"]
