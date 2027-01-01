# Level 2 · Fluent
"""Serves the page and tells it which camera to play. Nothing heavy passes through here.

The browser fetches the video from Caltrans and the boxes from the inference worker. That's
why this service can be tiny, and why the video keeps playing when the worker is down.
"""

import os
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles
from trafficml.cameras import Camera, get_camera

STATIC_DIR = Path(__file__).parent / "static"


def create_app(camera: Camera, ws_base: str = "") -> FastAPI:
    """`ws_base` is empty in the cluster: page and boxes share one hostname, and Cloudflare
    sends /ws/* to the worker. On the laptop it points at the worker's own port.
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    headers = {
        "Content-Security-Policy": content_security_policy(camera, ws_base),
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "X-Content-Type-Options": "nosniff",
        # DECISION: browsers and Cloudflare must ask before reusing a copy. Cloudflare keeps
        # .js and .css files for hours by default, so a release would show old code.
        "Cache-Control": "no-cache",
    }

    @app.middleware("http")
    async def add_headers(request: Request, call_next) -> Response:  # noqa: ANN001
        response = await call_next(request)
        response.headers.update(headers)
        return response

    @app.get("/healthz")
    def healthz() -> Response:
        return Response(status_code=200)

    @app.get("/api/camera")
    def current_camera() -> dict[str, str]:
        return {
            "id": camera.cam_id,
            "name": camera.name,
            "stream": camera.url,
            "ws": f"{ws_base}/ws/{camera.cam_id}",
        }

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True))  # last: it matches everything
    return app


def content_security_policy(camera: Camera, ws_base: str) -> str:
    """What the page may load. If someone ever got a script into it, that script could
    contact only these addresses.
    """
    stream = urlsplit(camera.url)
    return "; ".join(
        [
            "default-src 'self'",
            f"connect-src 'self' {stream.scheme}://{stream.netloc} {ws_base}".rstrip(),
            "media-src blob:",  # hls.js feeds the video element through a blob address
            "worker-src blob:",  # and unpacks segments in a background worker
            "frame-ancestors 'none'",
        ]
    )


def main() -> None:
    app = create_app(get_camera(os.environ["CAMERA_ID"]), os.environ.get("WS_BASE_URL", ""))
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), log_level="warning")
