# Level 2 · Fluent
"""Send detection messages to every open browser tab over WebSocket.

The inference loop runs in its own thread. Everything in Hub except `publish` runs on the
web server's event loop, so no locks are needed.
"""

import asyncio
import json
import logging
from collections import deque
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect

log = logging.getLogger(__name__)

# DECISION: keep about 90 s of messages and send them to every new visitor. A browser starts
# 25 to 40 s behind the live end, so the boxes for its first frames were sent before it came.
HISTORY_MESSAGES = 700  # 90 s at 7.5 fps
SLOW_CLIENT_LIMIT = HISTORY_MESSAGES + 300  # unsent messages before we give up on a visitor
MAX_CLIENTS = 200  # keeps a traffic spike from taking CPU away from the model
TRY_AGAIN_LATER = 1013  # WebSocket close code


class Hub:
    def __init__(self) -> None:
        self.history: deque[str] = deque(maxlen=HISTORY_MESSAGES)
        self.clients: set[asyncio.Queue[str]] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def publish(self, message: dict[str, Any]) -> None:
        """Called from the inference thread. Hands over the message and returns at once, so
        a slow visitor can never slow the model down.
        """
        if self.loop is None:
            raise RuntimeError("the web server hasn't started yet")
        text = json.dumps(message, separators=(",", ":"))
        self.loop.call_soon_threadsafe(self._fan_out, text)

    def _fan_out(self, text: str) -> None:
        self.history.append(text)
        for queue in list(self.clients):
            if queue.qsize() >= SLOW_CLIENT_LIMIT:
                self.clients.discard(queue)  # its sender notices and closes the connection
            else:
                queue.put_nowait(text)

    async def serve(self, websocket: WebSocket) -> None:
        """Send the history, then everything new, until the visitor leaves."""
        queue: asyncio.Queue[str] = asyncio.Queue()
        for text in self.history:
            queue.put_nowait(text)
        self.clients.add(queue)
        # Visitors never send anything, so the only thing to receive is their goodbye.
        goodbye = asyncio.create_task(websocket.receive())
        try:
            while queue in self.clients and not goodbye.done():
                next_message = asyncio.create_task(queue.get())
                await asyncio.wait({next_message, goodbye}, return_when=asyncio.FIRST_COMPLETED)
                if not next_message.done():
                    next_message.cancel()
                    break
                await websocket.send_text(next_message.result())
        except WebSocketDisconnect:
            pass
        finally:
            goodbye.cancel()
            self.clients.discard(queue)


def create_app(hub: Hub, cam_id: str, start_worker: Callable[[], None], is_alive: Callable[[], bool]) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        hub.loop = asyncio.get_running_loop()
        start_worker()  # only now, because publish() needs the event loop
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    def healthz() -> Response:
        """Is the inference loop still turning? DECISION: a dead camera doesn't count as
        unhealthy. Restarting this pod can't repair a camera at Caltrans.
        """
        return Response(status_code=200 if is_alive() else 503)

    @app.websocket("/ws/{requested_cam}")
    async def detections(websocket: WebSocket, requested_cam: str) -> None:
        if requested_cam != cam_id:
            await websocket.close()  # before accept, so the browser gets an HTTP 403
            return
        await websocket.accept()
        if len(hub.clients) >= MAX_CLIENTS:
            await websocket.close(TRY_AGAIN_LATER)
            return
        await hub.serve(websocket)

    return app
