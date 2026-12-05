# syntax=docker/dockerfile:1.7

# Build from the WARDIQ repository root:
#   docker build -f studio/Dockerfile -t wardiq-studio:local .
# Or via Docker Compose from studio/:
#   docker compose up --build

# Stage 1: Build the React + TypeScript + Vite frontend bundle
FROM node:22-alpine AS frontend-builder
WORKDIR /frontend

COPY studio/frontend/package.json studio/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY studio/frontend/ ./
RUN npm run build


# Stage 2: Production FastAPI + WARDIQ runtime serving both API and built SPA
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WARDIQ_STUDIO_DB_PATH=/data/db/wardiq_studio.db \
    WARDIQ_STUDIO_STORAGE_BACKEND=local \
    WARDIQ_STUDIO_STORAGE_DIR=/data/uploads \
    WARDIQ_STUDIO_FRONTEND_DIST=/app/frontend_dist \
    HF_HOME=/data/hf_cache

WORKDIR /app

# Install CPU-only PyTorch and Transformers for CLIP garment screening & embeddings,
# plus WARDIQ core dependencies and pinned Studio backend requirements.
COPY studio/backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir \
    --index-url https://download.pytorch.org/whl/cpu torch torchvision \
    && pip install --no-cache-dir \
       transformers safetensors threadpoolctl pyyaml pandas joblib \
    && pip install --no-cache-dir -r /app/backend/requirements.txt

# Install the local WARDIQ package directly from the repository build context
# (only pyproject.toml, src/, and configs/ — never datasets, artifacts, or secrets).
COPY pyproject.toml README.md /opt/wardiq/
COPY src /opt/wardiq/src
COPY configs /opt/wardiq/configs
RUN pip install --no-cache-dir -e "/opt/wardiq[data,color,ml]" -r /app/backend/requirements.txt

# Copy WARDIQ Studio backend code, immutable curated demo seed assets, and sample-gallery fixtures
COPY studio/backend/app /app/backend/app
COPY studio/backend/seed_assets /app/backend/seed_assets
COPY studio/demo_upload_samples /app/demo_upload_samples
COPY studio/ASSET_SOURCES.md /app/ASSET_SOURCES.md
COPY --from=frontend-builder /frontend/dist /app/frontend_dist
COPY studio/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh && chmod +x /usr/local/bin/docker-entrypoint.sh

RUN mkdir -p /data/db /data/uploads /data/hf_cache

WORKDIR /app/backend
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=25s --retries=4 \
    CMD python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3); assert r.status == 200"

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
