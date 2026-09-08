FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY apps/api ./apps/api
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev
COPY alembic.ini ./
RUN useradd --create-home app
USER app
EXPOSE 8000
CMD [".venv/bin/uvicorn", "payflux.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
