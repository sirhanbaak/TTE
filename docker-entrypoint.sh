#!/bin/sh
# Entrypoint container: siapkan state persisten lalu jalankan server.
set -e

# Direktori state (bisa berada di volume persisten Railway).
mkdir -p certs data/uploads signed

# Buat sertifikat demo sekali saja jika belum ada di volume.
# Passphrase diambil dari TTE_PASSPHRASE (default demo1234).
if [ ! -f certs/demo.p12 ]; then
    echo "[entrypoint] certs/demo.p12 belum ada, membuat sertifikat demo..."
    python app/generate_cert.py
fi

exec uvicorn app.web:app --host 0.0.0.0 --port "${PORT:-8000}"
