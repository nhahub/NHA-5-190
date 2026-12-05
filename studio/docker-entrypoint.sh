#!/bin/sh
set -eu

mkdir -p /data/db /data/uploads /data/hf_cache

echo "[wardiq-studio] Applying pending SQLite migrations..."
python -m app.cli migrate

echo "[wardiq-studio] Starting Uvicorn on 0.0.0.0:8000..."
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
