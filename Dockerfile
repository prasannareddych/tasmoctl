# ── Build stage ──────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── Runtime stage ─────────────────────────────────────────────────────────────
FROM python:3.12-slim

LABEL org.opencontainers.image.title="Tasmota Coordinator"
LABEL org.opencontainers.image.description="Resilient state-aware scheduler for Tasmota devices"

# Non-root user for safety
RUN useradd -m -u 1000 coordinator

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# App files
WORKDIR /app
COPY coordinator.py dashboard.html ./

# Data volume — SQLite lives here
RUN mkdir -p /data && chown coordinator:coordinator /data
VOLUME ["/data"]

USER coordinator

EXPOSE 8080

# Environment defaults (all overridable at runtime)
ENV DB_PATH=/data/schedules.db \
    LISTEN_HOST=0.0.0.0 \
    LISTEN_PORT=8080 \
    POLL_INTERVAL=30 \
    LOG_LEVEL=INFO

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/api/devices')" || exit 1

CMD ["python", "coordinator.py"]
