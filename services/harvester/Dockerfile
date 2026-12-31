# Level 3 · Aware
# One harvest run, then exit. Build it from the repo root, so shared code in libs/ can be
# added later:  docker build -f services/harvester/Dockerfile .
FROM python:3.11-slim-trixie

ENV PYTHONUNBUFFERED=1 \
    HARVEST_SPOOL_DIR=/spool

# DECISION: a fixed numeric user. Kubernetes can only prove "not root" from a number.
RUN useradd --uid 10001 --no-create-home app \
    && install --directory --owner=10001 /spool

WORKDIR /app
COPY services/harvester/pyproject.toml ./
COPY services/harvester/src ./src
RUN pip install --no-cache-dir .

USER 10001
# Smoke test: a missing library on arm64 fails the build, not the first run.
RUN python -c "import harvester.main"

ENTRYPOINT ["python", "-m", "harvester"]