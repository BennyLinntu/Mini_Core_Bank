# syntax=docker/dockerfile:1

# Stage 1: install the exact versions from uv.lock and build the package.
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY README.md ./
COPY db/migrations db/migrations
COPY src src
RUN uv sync --frozen --no-dev --no-editable

# Stage 2: only the result. No build tools, no root user.
FROM python:3.13-slim
RUN useradd --system --uid 10001 --no-create-home bank
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/health/ready', timeout=2)"]
ENTRYPOINT ["bank"]
CMD ["serve", "--host", "0.0.0.0"]
