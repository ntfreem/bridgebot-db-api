# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    KB_API_HOST=0.0.0.0 KB_API_PORT=8080 KB_EMBED_CACHE=/models/fastembed

WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the existing query-embedding model (fastembed ONNX-Q BAAI/bge-small-en-v1.5, ~67 MB) into the image so
# production can run with KB_EMBED_LOCAL_FILES_ONLY=true and no outbound network access.
ARG PRELOAD_MODEL=true
RUN if [ "$PRELOAD_MODEL" = "true" ]; then \
      python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/models/fastembed')"; \
    fi

COPY app ./app
RUN useradd --system --uid 10001 kbapi && mkdir -p /models && chown -R kbapi /srv /models
USER kbapi

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/v1/health', timeout=3).status == 200 else 1)"

# One worker per container; scale with replicas. Uvicorn handles SIGTERM gracefully (pool closed in lifespan).
CMD ["sh", "-c", "exec uvicorn app.main:app --host ${KB_API_HOST} --port ${KB_API_PORT} --proxy-headers --timeout-graceful-shutdown 20 --no-server-header"]

FROM base AS test
USER root
COPY requirements-test.txt .
RUN pip install -r requirements-test.txt
COPY tests ./tests
COPY scripts ./scripts
COPY pyproject.toml .
USER kbapi
CMD ["python", "-m", "pytest", "-p", "no:cacheprovider"]
