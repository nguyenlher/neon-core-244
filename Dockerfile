FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LOG_DIR=/app/logs

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev

COPY optibot ./optibot
COPY main.py ./

ENV PATH="/app/.venv/bin:$PATH"
ENTRYPOINT ["python", "main.py"]
