# Level 2 · Fluent
"""One harvest run: sample every camera once, upload, exit.

DECISION: a one-shot run started by a scheduler, not a loop that never ends. Every run
starts clean (no leaks, fresh credentials), and the same command becomes a Kubernetes
CronJob later.
"""

import logging

from harvester.config import CAMERAS, Settings
from harvester.sampler import sample
from harvester.store import drain, save

log = logging.getLogger("harvester")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()

    captured = capture_all(settings)
    uploaded, pending = drain(settings.spool_dir, settings.bucket)

    log.info("run finished captured=%d/%d uploaded=%d pending=%d", captured, len(CAMERAS), uploaded, pending)
    return 0 if captured and not pending else 1


def capture_all(settings: Settings) -> int:
    """Sample cameras one after another, so there is never more than one open connection."""
    captured = 0
    for camera in CAMERAS:
        try:
            frame = sample(camera)
            save(frame, settings.spool_dir)
        except Exception as error:  # DECISION: one broken camera must not cost the other five
            log.warning("camera failed cam=%s %s: %s", camera.cam_id, type(error).__name__, error)
            continue
        captured += 1
        log.info("captured cam=%s seq=%d brightness=%.1f bytes=%d",
                 frame.cam_id, frame.seq, frame.brightness, len(frame.jpeg))
    return captured
