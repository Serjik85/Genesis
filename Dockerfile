ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.8
ARG PYTHON_IMAGE=python:3.13-slim

FROM node:24-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE}
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app

ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY genesis ./genesis
COPY migrations ./migrations
COPY alembic.ini ./
COPY tools/rollout_check.py ./tools/rollout_check.py
COPY tools/public_release_check.py ./tools/public_release_check.py

COPY --from=frontend /frontend/dist ./genesis/static/ui

RUN useradd --uid 10001 --create-home genesis

USER genesis
EXPOSE 8000

CMD ["uvicorn", "genesis.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
