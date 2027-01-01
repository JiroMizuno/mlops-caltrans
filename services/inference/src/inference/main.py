# Level 1 · Own it
"""The inference worker: live video in, one JSON message with boxes out per frame.

Two threads. The main one runs the web server, the other the loop below:
segment -> frames in order -> detect -> track -> publish.
"""

import logging
import threading
import time
from typing import Any

import uvicorn
from trafficml.hls import Clip, HlsReader, StreamError, decode_frames
from trafficml.model_loader import load_model

from inference.config import Settings
from inference.detector import Detector
from inference.tracker import Track, VehicleTracker
from inference.ws_server import Hub, create_app

log = logging.getLogger("inference")

CAMERA_FPS = 15  # every shortlisted camera (Week 0 probe)
STUCK_AFTER_S = 180  # far longer than one segment plus the longest retry pause


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()

    model = load_model(settings.model_uri, settings.model_sha256)
    detector = Detector(model, settings.threads)
    tracker = VehicleTracker(fps=CAMERA_FPS / settings.stride)
    reader = HlsReader(settings.camera.url)
    hub = Hub()

    crashed = threading.Event()

    def worker() -> None:
        try:
            run(settings, reader, detector, tracker, hub)
        except Exception:
            # DECISION: a bug in the loop ends the whole process. Otherwise the web server
            # would stay up and look healthy with no boxes; Kubernetes restarts a dead one.
            log.exception("inference loop crashed")
            crashed.set()
            server.should_exit = True

    app = create_app(
        hub,
        settings.camera.cam_id,
        start_worker=lambda: threading.Thread(target=worker, daemon=True).start(),
        is_alive=lambda: time.monotonic() - reader.last_active < STUCK_AFTER_S,
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="0.0.0.0",
            port=settings.port,
            log_level="warning",
            # Compressing for every visitor would cost CPU that the model needs.
            ws_per_message_deflate=False,
            timeout_graceful_shutdown=3,
        )
    )
    log.info("serving cam=%s model=%s", settings.camera.cam_id, settings.model_version)
    server.run()
    return 1 if crashed.is_set() else 0


def run(settings: Settings, reader: HlsReader, detector: Detector, tracker: VehicleTracker, hub: Hub) -> None:
    """Work through the stream segment by segment, forever."""
    for clip in reader.clips():
        if clip.after_gap:
            log.info("video jumped, starting tracks over seq=%d", clip.seq)
            tracker.reset()
        try:
            process_clip(clip, settings, detector, tracker, hub)
        except StreamError as error:  # one broken segment must not stop the worker
            log.warning("skipping segment seq=%d: %s", clip.seq, error)
            tracker.reset()


def process_clip(clip: Clip, settings: Settings, detector: Detector, tracker: VehicleTracker, hub: Hub) -> None:
    """Detect, track and publish every kept frame of one segment, then log the cost.

    DECISION: every kept frame, in order, never "only the newest". Segments arrive in bursts
    of 10 to 14 seconds, so a newest-only reader drops almost everything (Week 0: 1 fps).
    """
    started, cpu_started = time.monotonic(), time.process_time()
    frames, offset_s, detect_s = 0, 0.0, 0.0
    for offset_s, image in decode_frames(clip.video, settings.stride):
        detect_started = time.monotonic()
        detections = detector.detect(image)
        detect_s += time.monotonic() - detect_started

        tracks = tracker.update(detections)
        height, width = image.shape[:2]
        hub.publish(to_message(settings, clip.seq, offset_s, tracks, width, height))
        frames += 1

    if frames:
        video_s = offset_s + settings.stride / CAMERA_FPS
        # load: share of real time the worker needs, above 100% it falls behind.
        # cores: CPUs in use on average, the number ADR-002 still has to replace its guess with.
        log.info(
            "segment seq=%d frames=%d video=%.1fs detect=%.0fms load=%.0f%% cores=%.2f clients=%d",
            clip.seq, frames, video_s, 1000 * detect_s / frames,
            100 * (time.monotonic() - started) / video_s,
            (time.process_time() - cpu_started) / video_s, len(hub.clients),
        )  # fmt: skip


def to_message(
    settings: Settings, seq: int, offset_s: float, tracks: list[Track], width: int, height: int
) -> dict[str, Any]:
    """The contract with the page (plan section 4.1). Boxes are fractions of the image, so
    the page can draw them at any size.
    """
    size = [width, height, width, height]
    return {
        "cam": settings.camera.cam_id,
        "seq": seq,
        "off": round(offset_s, 3),
        "model": settings.model_version,
        "tracks": [
            {
                "id": track.track_id,
                "cls": track.label,
                "conf": round(track.confidence, 2),
                "box": [round(float(value), 4) for value in track.box / size],
            }
            for track in tracks
        ],
    }
