# Level 2 · Fluent
"""The cameras we may serve. The worker and the web page both look a camera up here, so
they can't disagree about which stream an ID means."""

from dataclasses import dataclass

STREAM_URL = "https://wzmedia.dot.ca.gov/D7/CCTV-{code}.stream/playlist.m3u8"


@dataclass(frozen=True)
class Camera:
    cam_id: str  # the same ID as in the frames bucket and in every detection message
    name: str  # shown to visitors
    url: str


# The harvester keeps its own copy of this list for now: it is collecting the test set, and
# changing it means a new image. Move it over once the test set is frozen.
CAMERAS: dict[str, Camera] = {
    camera.cam_id: camera
    for camera in (
        Camera("d7-97", "SR-170 at Oxnard St", STREAM_URL.format(code="097")),
        Camera("d7-136", "I-10 at Fremont Ave", STREAM_URL.format(code="136")),
        Camera("d7-220", "SR-1 at Crenshaw Blvd", STREAM_URL.format(code="220")),
        Camera("d7-31", "I-5 at Zoo Drive", STREAM_URL.format(code="31")),
        Camera("d7-222", "SR-107 at Carson Blvd", STREAM_URL.format(code="222")),
        Camera("d7-223", "SR-107 at Torrance Blvd", STREAM_URL.format(code="223")),
    )
}


def get_camera(cam_id: str) -> Camera:
    """Look a camera up, and say what would have worked if the ID is wrong."""
    if cam_id not in CAMERAS:
        raise ValueError(f"unknown camera {cam_id!r}, expected one of {', '.join(CAMERAS)}")
    return CAMERAS[cam_id]
