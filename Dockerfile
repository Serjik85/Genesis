FROM ghcr.io/astral-sh/uv:0.13.8 AS uv
FROM python:3.14-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY genesis ./genesis
COPY migrations ./migrations
COPY alembic.ini ./
RUN useradd --uid 10001 --create-home genesis
USER genesis
EXPOSE 8000
CMD ["uvicorn", "genesis.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
