FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

COPY pyproject.toml README.md ./
COPY lingobuddy ./lingobuddy
COPY runner.py ./

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir ".[gcp]"

RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/data/runtime \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

CMD ["sh", "-c", "adk web --host 0.0.0.0 --port ${PORT}"]
