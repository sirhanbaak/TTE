# Image produksi demo TTE (FastAPI + pyHanko).
# Dipakai untuk Hugging Face Spaces (sdk: docker, app_port: 8000 di README).
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Instal dependensi lebih dulu agar layer cache Docker optimal.
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY app/ app/
COPY trust/ trust/
COPY input/ input/
COPY tests/ tests/
COPY docker-entrypoint.sh .

RUN chmod +x docker-entrypoint.sh \
    && mkdir -p certs data/uploads signed

EXPOSE 8000

ENTRYPOINT ["./docker-entrypoint.sh"]
