FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY resmi_gazete_cli ./resmi_gazete_cli

RUN pip install --upgrade pip && pip install ".[mcp,pdf]" \
    && useradd --create-home --shell /bin/bash rguser \
    && chown -R rguser:rguser /app

USER rguser

ENTRYPOINT ["rgazete"]
CMD ["--help"]
