# ── Stage 1: Build Frontend (React + Tailwind) ───────────────────────────
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --prefer-offline --no-audit

COPY frontend/ ./
RUN npm run build

# ── Stage 2: Python Dependencies ───────────────────────────────────────────
FROM python:3.12-slim AS python-builder

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── Stage 3: Minimal Runtime ──────────────────────────────────────────────
FROM python:3.12-slim

LABEL org.opencontainers.image.title="tasmoctl"
LABEL org.opencontainers.image.description="Resilient state-aware scheduler and manager for Tasmota devices"
LABEL org.opencontainers.image.source="https://github.com/prasannreddych/tasmoctl"

# Install su-exec for stepping down permissions safely
RUN apt-get update && apt-get install -y --no-install-recommends gosu && rm -rf /var/lib/apt/lists/*

# Non-root user for security (UID 1000)
RUN useradd -m -u 1000 coordinator

# Copy Python packages from builder
COPY --from=python-builder /install /usr/local

# App source and static files
WORKDIR /app
COPY app/ ./app/
COPY --from=frontend-builder /build/static/ ./static/
COPY pyproject.toml README.md ./
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Install package in editable/wheel form
RUN pip install --no-cache-dir --no-deps -e .

# Data volume for SQLite persistence
RUN mkdir -p /data && chown -R coordinator:coordinator /data /app && chmod 777 /data
VOLUME ["/data"]

EXPOSE 8080

# Environment defaults
ENV DB_PATH=/data/schedules.db \
    LISTEN_HOST=0.0.0.0 \
    LISTEN_PORT=8080 \
    POLL_INTERVAL=30 \
    LOG_LEVEL=INFO \
    PYTHONUNBUFFERED=1

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/api/health')" || exit 1

ENTRYPOINT ["/entrypoint.sh"]
