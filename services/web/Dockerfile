# Level 3 · Aware
# The public page. Build it from the repo root, because it needs libs/ too:
#   docker build -f services/web/Dockerfile .
FROM python:3.11-slim-trixie

ENV PYTHONUNBUFFERED=1

RUN useradd --uid 10001 --no-create-home app

WORKDIR /app
# DECISION: the video player and the font are served from our own site, pinned by checksum.
# Loading them from a CDN would let a third party change the code that visitors run.
ADD --checksum=sha256:abcddc768851c45d70afb3edade9b3e5a2307e2d8380232446b0d51073e1a14e \
    https://registry.npmjs.org/hls.js/-/hls.js-1.7.5.tgz /tmp/hls.tgz
ADD --checksum=sha256:ebe78a88e926b8a23c34248aa9188e9074a5b5073a9cea0a3e337360f311d303 \
    https://registry.npmjs.org/@fontsource-variable/overpass/-/overpass-6.0.2.tgz /tmp/font.tgz

COPY libs/trafficml ./libs/trafficml
COPY services/web/pyproject.toml ./
COPY services/web/src ./src
RUN tar -xzf /tmp/hls.tgz -C src/web/static --strip-components=2 package/dist/hls.light.min.js \
    && tar -xzf /tmp/font.tgz -C src/web/static --strip-components=2 package/files/overpass-latin-wght-normal.woff2 \
    && pip install --no-cache-dir ./libs/trafficml . \
    && rm /tmp/hls.tgz /tmp/font.tgz

USER 10001
# Smoke test: a file that didn't make it into the package fails the build.
RUN python -c "from web.main import STATIC_DIR as d; assert (d / 'index.html').exists() and (d / 'hls.light.min.js').exists()"

EXPOSE 8000
ENTRYPOINT ["python", "-m", "web"]
