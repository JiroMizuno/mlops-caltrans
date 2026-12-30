# Level 2 · Fluent
"""Take one still frame from a live HLS camera.

This is a snapshot, not a stream reader: it downloads the newest segment, keeps one
frame and disconnects. The in-order reader for the inference worker is separate work.
"""

import io
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from urllib.parse import urljoin

import av
import requests
from PIL import Image, ImageStat
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from harvester.config import Camera

log = logging.getLogger(__name__)

USER_AGENT = "traffic-mlops-harvester/0.1 (+https://github.com/JiroMizuno/mlops-caltrans)"
TIMEOUT_S = (5, 10)  # connect, read
RETRIES = 2  # network errors and 5xx
MAX_ATTEMPTS = 8  # per camera, when Caltrans answers 403
RETRY_PAUSE_S = 3
JPEG_QUALITY = 95  # test-set frames shouldn't carry a second round of visible compression


class StreamError(Exception):
    """The camera answered, but not with usable video."""


@dataclass(frozen=True)
class Segment:
    url: str
    seq: int  # HLS media sequence number


@dataclass(frozen=True)
class Frame:
    cam_id: str
    captured_at: datetime  # UTC download time; the picture itself is ~10-30 s older
    seq: int
    offset_s: float  # seconds into the segment
    width: int
    height: int
    brightness: float  # mean gray level 0-255, for the day/night tag in v1
    jpeg: bytes


def new_http_session() -> requests.Session:
    """Session that retries network errors and 5xx. `sample` decides about 403 and 404."""
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=RETRIES, backoff_factor=1, status_forcelist=(500, 502, 503, 504))
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def sample(camera: Camera) -> Frame:
    """Sample one camera, trying again when Caltrans answers 403.

    DECISION: a 403 is retried, a 404 is not. Caltrans' servers refuse a share of requests
    at random, even for working streams, so a 403 says nothing about the camera. A 404 does.
    """
    for _ in range(MAX_ATTEMPTS - 1):
        try:
            return sample_once(camera)
        except requests.HTTPError as error:
            if error.response.status_code != HTTPStatus.FORBIDDEN:
                raise
        log.info("got a 403, trying again cam=%s", camera.cam_id)
        time.sleep(RETRY_PAUSE_S)
    return sample_once(camera)  # last try: a 403 here counts as a failure


def sample_once(camera: Camera) -> Frame:
    """Playlist -> newest segment -> one frame -> JPEG, over a connection of its own.

    A shared connection could stay on a server that refuses everything, and lose every
    camera after it.
    """
    with new_http_session() as http:
        playlist_url, playlist = fetch_media_playlist(http, camera.url)
        segment = newest_segment(playlist, playlist_url)
        video = fetch(http, segment.url).content
    captured_at = datetime.now(UTC)
    image, offset_s = decode_middle_frame(video)
    return Frame(
        cam_id=camera.cam_id,
        captured_at=captured_at,
        seq=segment.seq,
        offset_s=round(offset_s, 3),
        width=image.width,
        height=image.height,
        brightness=round(ImageStat.Stat(image.convert("L")).mean[0], 1),
        jpeg=encode_jpeg(image),
    )


def fetch(http: requests.Session, url: str) -> requests.Response:
    response = http.get(url, timeout=TIMEOUT_S)
    response.raise_for_status()
    return response


def fetch_media_playlist(http: requests.Session, url: str) -> tuple[str, str]:
    """Return (url, text) of the playlist that lists segments, following a master playlist."""
    text = fetch(http, url).text
    if "#EXTM3U" not in text:
        raise StreamError("not an HLS playlist")
    if "#EXT-X-STREAM-INF" not in text:
        return url, text
    variant_url = urljoin(url, uri_lines(text)[0])  # Caltrans offers a single variant
    return variant_url, fetch(http, variant_url).text


def newest_segment(playlist: str, playlist_url: str) -> Segment:
    """Last listed segment. Its number is the playlist's first number plus its position."""
    uris = uri_lines(playlist)
    if not uris:
        raise StreamError("playlist has no segments")
    first_seq = 0  # the HLS default when the tag is missing
    for line in playlist.splitlines():
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            first_seq = int(line.split(":", 1)[1])
    return Segment(url=urljoin(playlist_url, uris[-1]), seq=first_seq + len(uris) - 1)


def uri_lines(playlist: str) -> list[str]:
    lines = (line.strip() for line in playlist.splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def decode_middle_frame(video: bytes) -> tuple[Image.Image, float]:
    """Return the frame halfway through the segment and its offset in seconds.

    DECISION: the middle frame, not the first. The first is a keyframe, and most frames
    the serving model sees are not, so a keyframe-only test set would look different
    from production.
    """
    with av.open(io.BytesIO(video), mode="r") as container:
        frame_count = len([packet for packet in container.demux(video=0) if packet.size])

    chosen, start_s = None, 0.0
    with av.open(io.BytesIO(video), mode="r") as container:
        for index, frame in enumerate(container.decode(video=0)):
            if index == 0:
                start_s = frame.time or 0.0
            chosen = frame
            if index >= frame_count // 2:
                break
    if chosen is None:
        raise StreamError("segment has no decodable video")
    return chosen.to_image(), (chosen.time or 0.0) - start_s


def encode_jpeg(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()
