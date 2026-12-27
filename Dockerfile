FROM node:24-slim AS site
WORKDIR /site
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv
WORKDIR /app
# numpy reserves memory for every CPU thread it may use, and this server needs only one.
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 UV_NO_CACHE=1 OPENBLAS_NUM_THREADS=1

# Packages and the model change rarely, so they come first and stay cached.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/dhoondo/__init__.py backend/dhoondo/settings.py backend/dhoondo/get_model.py backend/dhoondo/
RUN PYTHONPATH=backend python -m dhoondo.get_model

COPY README.md ./
COPY backend/dhoondo backend/dhoondo
COPY config config
# The product index travels with the site, so a small catalogue needs no separate database.
COPY data data
RUN uv sync --frozen --no-dev
COPY --from=site /site/dist frontend/dist

RUN useradd --create-home app && chown -R app data
USER app
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn dhoondo.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
