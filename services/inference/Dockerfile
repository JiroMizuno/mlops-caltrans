# Level 3 · Aware
# The inference worker. Build it from the repo root, because it needs libs/ too:
#   docker build -f services/inference/Dockerfile .
FROM python:3.11-slim-trixie

ENV PYTHONUNBUFFERED=1

RUN useradd --uid 10001 --no-create-home app

WORKDIR /app
COPY libs/trafficml ./libs/trafficml
COPY services/inference/pyproject.toml ./
COPY services/inference/src ./src
# DECISION: swap OpenCV for its headless build. "trackers" pulls in the desktop one, which
# needs graphics libraries that this image doesn't have. Both provide the same cv2 module.
RUN pip install --no-cache-dir "./libs/trafficml[hls,model]" . \
    && pip uninstall --yes opencv-python opencv-python-headless \
    && pip install --no-cache-dir "opencv-python-headless>=4.10"

USER 10001
# Smoke test: a missing library on arm64 fails the build, not the first start.
RUN python -c "import inference.main"

EXPOSE 8000
ENTRYPOINT ["python", "-m", "inference"]
