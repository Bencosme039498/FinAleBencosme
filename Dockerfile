# syntax=docker/dockerfile:1
# FinAle Bencosme — single-container build: Next.js static export served by FastAPI on port 8000.

# ---------- Stage 1: build the frontend static export ----------
FROM node:22-slim AS frontend
WORKDIR /app/frontend
ENV NEXT_TELEMETRY_DISABLED=1

# Install dependencies first (cached unless the manifests change)
COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

# Build the static export -> /app/frontend/out
COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: Python runtime ----------
FROM python:3.12-slim AS runtime

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/backend/.venv \
    DB_PATH=/app/db/finally.db

WORKDIR /app/backend

# Install third-party dependencies only (cached unless the lockfile changes)
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Copy the backend source and install the project itself
COPY backend/ ./
RUN uv sync --frozen --no-dev

# Frontend build output, served by FastAPI StaticFiles
COPY --from=frontend /app/frontend/out ./static

# SQLite lives on the volume mounted at /app/db
RUN mkdir -p /app/db
VOLUME ["/app/db"]

ENV PATH="/app/backend/.venv/bin:$PATH"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
