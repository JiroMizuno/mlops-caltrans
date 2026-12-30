# Level 2 · Fluent
"""Cameras and settings. Everything that changes between laptop and cluster is an env var."""

import os
from dataclasses import dataclass
from pathlib import Path

STREAM_URL = "https://wzmedia.dot.ca.gov/D7/CCTV-{code}.stream/playlist.m3u8"
DEFAULT_SPOOL_DIR = Path.home() / ".local/share/traffic-harvester/spool"


@dataclass(frozen=True)
class Camera:
    cam_id: str
    url: str


# DECISION: a fixed list, not the Caltrans feed. In Week 0 the feed marked 18 of 30
# cameras "in service" that returned 404, so it adds a dependency without adding trust.
# Spare if one dies: d7-97, code "097" (SR-170, Oxnard St).
CAMERAS: tuple[Camera, ...] = (
    Camera("d7-97", STREAM_URL.format(code="097")),  # SR-170, Oxnard St
    Camera("d7-136", STREAM_URL.format(code="136")),  # I-10, Fremont Ave
    Camera("d7-220", STREAM_URL.format(code="220")),  # SR-1, Crenshaw Blvd
    Camera("d7-31", STREAM_URL.format(code="31")),  # I-5, Zoo Drive
    Camera("d7-222", STREAM_URL.format(code="222")),  # SR-107, Carson Blvd
    Camera("d7-223", STREAM_URL.format(code="223")),  # SR-107, Torrance Blvd
)


@dataclass(frozen=True)
class Settings:
    bucket: str
    spool_dir: Path

    @classmethod
    def from_env(cls) -> "Settings":
        """Fail at start-up, not after sampling, if the bucket isn't set."""
        return cls(
            bucket=os.environ["HARVEST_BUCKET"],
            spool_dir=Path(os.environ.get("HARVEST_SPOOL_DIR", DEFAULT_SPOOL_DIR)),
        )
