# Level 1 · Own it
"""Read a live HLS camera in order, and know where every frame sits in the stream.

HLS is a small text file (the playlist) that lists the newest video files (segments, 10 to
14 seconds each here). The server adds a segment at the end and drops the oldest one.

Each frame is named by (seq, off): the segment's number and the seconds into it. Caltrans
playlists carry no clock time, so this pair is the only thing the worker and a visitor's
browser both know. The boxes on the page are matched to the video with it.
"""

import io
import logging
import socket
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

import av
import numpy as np
import requests
from requests.adapters import HTTPAdapter

log = logging.getLogger(__name__)

USER_AGENT = "traffic-mlops/0.1 (+https://github.com/JiroMizuno/mlops-caltrans)"
TIMEOUT_S = (5, 10)  # connect, read
# DECISION: many quick tries. On Jan 1, 2027 Caltrans' working servers refused about four of
# five new connections, so several failures in a row are normal. Visitors watch about 39 s
# behind the live end, so a few seconds of retrying cost nothing.
RETRY_PAUSE_S = 0.5
OUTAGE_AFTER = 30  # failures in a row before we call it an outage and slow down
OUTAGE_PAUSE_S = 10
SKIP_UNREACHABLE_S = 300  # leave out a server that doesn't even accept a connection
STALE_AFTER_S = 60  # a playlist that stops moving for this long counts as a failure
RESTART_MARGIN = 10  # numbers that fall back further than this mean the stream restarted


class StreamError(Exception):
    """The camera answered, but not with usable video."""


@dataclass(frozen=True)
class Segment:
    seq: int  # HLS media sequence number
    url: str


@dataclass(frozen=True)
class Playlist:
    segments: list[Segment]
    target_s: float  # the longest segment, as announced by the server


@dataclass(frozen=True)
class Clip:
    seq: int
    video: bytes
    after_gap: bool  # True if this clip doesn't follow the previous one


class HlsReader:
    """Yields every new segment once, oldest first, for as long as the process runs."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.last_seq: int | None = None
        self.turn = 0  # whose turn it is in the list of servers; moves on after every failure
        self.skip_until: dict[str, float] = {}  # server address -> when to try it again
        self.last_new = time.monotonic()  # when the last new segment arrived
        self.last_active = time.monotonic()  # proof of life for the health check

    def clips(self) -> Iterator[Clip]:
        """Follow the stream. Failures are retried forever: a camera that is down now may
        be back in an hour, and restarting the process wouldn't bring it back sooner.
        """
        failures = 0
        while True:
            address = "unknown server"
            try:
                address = self._next_server()
                for clip in self._follow_one_server(address):
                    failures = 0
                    yield clip
            except (requests.RequestException, StreamError) as error:
                failures += 1
                self.turn += 1
                pause = RETRY_PAUSE_S if failures < OUTAGE_AFTER else OUTAGE_PAUSE_S
                log.warning("stream failed on %s, retry %d in %.1f s: %s", address, failures, pause, describe(error))
                self.last_active = time.monotonic()
                time.sleep(pause)

    def _next_server(self) -> str:
        """Servers take turns. Those that couldn't be reached lately are left out, unless
        that would leave none.
        """
        servers = server_addresses(self.url)
        now = time.monotonic()
        reachable = [address for address in servers if self.skip_until.get(address, 0) <= now]
        candidates = reachable or servers
        return candidates[self.turn % len(candidates)]

    def _follow_one_server(self, address: str) -> Iterator[Clip]:
        """Poll the playlist and download what is new, until something fails.

        DECISION: any failure ends the connection, and the next try goes to the next server.
        Four servers answer for Caltrans' one hostname. Some can be down, and the others
        refuse many connections with a 403. Once a connection works, we stay on it.
        """
        with open_session(self.url, address) as http:
            try:
                playlist_url = resolve_media_playlist(http, self.url)
            except requests.ConnectionError:  # not even a refusal: nobody answers there
                self.skip_until[address] = time.monotonic() + SKIP_UNREACHABLE_S
                raise
            log.info("reading from server %s", address)
            while True:
                loaded_at = self.last_active = time.monotonic()
                playlist = parse_playlist(fetch(http, playlist_url).text, playlist_url)
                fresh, after_gap = select_new(playlist.segments, self.last_seq)

                for segment in fresh:
                    video = fetch(http, segment.url).content
                    self.last_seq, self.last_new = segment.seq, time.monotonic()
                    yield Clip(segment.seq, video, after_gap)
                    after_gap = False

                if time.monotonic() - self.last_new > STALE_AFTER_S:
                    raise StreamError(f"no new segment for {STALE_AFTER_S} s")
                # The waiting times are the HLS standard's own rule (RFC 8216, 6.3.4), and
                # they keep us from loading Caltrans' servers more than a video player does.
                wait_s = playlist.target_s if fresh else playlist.target_s / 2
                time.sleep(max(0.0, loaded_at + wait_s - time.monotonic()))


def select_new(segments: list[Segment], last_seq: int | None) -> tuple[list[Segment], bool]:
    """Pick the segments to read next, and say whether they follow the last one read.

    DECISION: read everything the playlist still lists, also on the first read. Visitors
    watch about three segments behind the live end, so after a restart those older segments
    are the ones on their screens. If the worker is too slow, the list moves on without it
    and whole segments are skipped. Tracking copes with one clean cut, not with a clip that
    has frames missing all over.
    """
    if last_seq is None or segments[-1].seq < last_seq - RESTART_MARGIN:
        return segments, True  # first read, or the stream restarted with lower numbers
    fresh = [segment for segment in segments if segment.seq > last_seq]
    after_gap = bool(fresh) and fresh[0].seq != last_seq + 1
    return fresh, after_gap


def server_addresses(url: str) -> list[str]:
    """Every address behind the camera's hostname. Asked again before each connection,
    because the list can change while the worker runs for weeks.
    """
    hostname = urlsplit(url).hostname
    try:
        answers = socket.getaddrinfo(hostname, None, socket.AF_INET, socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise StreamError(f"no DNS answer for {hostname}") from error
    return sorted({answer[4][0] for answer in answers})  # sorted: DNS shuffles the order


class OneServerAdapter(HTTPAdapter):
    """Sends a session's requests to one chosen address instead of whatever DNS puts first.

    Only the address changes. The server still sees the real hostname, and its certificate
    is still checked against that name.
    """

    def __init__(self, hostname: str, address: str) -> None:
        self.hostname, self.address = hostname, address
        super().__init__()

    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        super().init_poolmanager(*args, server_hostname=self.hostname, **kwargs)

    def send(self, request: requests.PreparedRequest, *args: Any, **kwargs: Any) -> requests.Response:
        request.headers["Host"] = urlsplit(request.url).netloc
        request.url = request.url.replace(f"//{self.hostname}", f"//{self.address}", 1)
        return super().send(request, *args, **kwargs)


def open_session(url: str, address: str) -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    parts = urlsplit(url)
    session.mount(f"{parts.scheme}://{parts.netloc}", OneServerAdapter(parts.hostname, address))
    return session


def resolve_media_playlist(http: requests.Session, url: str) -> str:
    """Return the URL of the playlist that lists segments, following a master playlist."""
    text = fetch(http, url).text
    if "#EXT-X-STREAM-INF" not in text:
        return url
    return urljoin(url, uri_lines(text)[0])  # Caltrans offers a single variant


def parse_playlist(text: str, url: str) -> Playlist:
    """A segment's number is the playlist's first number plus its position in the list."""
    if not text.startswith("#EXTM3U"):
        raise StreamError("not an HLS playlist")
    uris = uri_lines(text)
    if not uris:
        raise StreamError("playlist has no segments")
    first_seq = int(tag_value(text, "#EXT-X-MEDIA-SEQUENCE:", default="0"))
    target_s = float(tag_value(text, "#EXT-X-TARGETDURATION:", default="10"))
    segments = [Segment(first_seq + i, urljoin(url, uri)) for i, uri in enumerate(uris)]
    return Playlist(segments, target_s)


def tag_value(text: str, tag: str, default: str) -> str:
    return next((line[len(tag) :] for line in text.splitlines() if line.startswith(tag)), default)


def uri_lines(text: str) -> list[str]:
    lines = (line.strip() for line in text.splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def fetch(http: requests.Session, url: str) -> requests.Response:
    response = http.get(url, timeout=TIMEOUT_S)
    response.raise_for_status()
    return response


def describe(error: Exception) -> str:
    """Short text for the log: the status code if there is one, without the long URL."""
    response = getattr(error, "response", None)
    if response is not None:
        return f"HTTP {response.status_code}"
    return f"{type(error).__name__}: {error}" if isinstance(error, StreamError) else type(error).__name__


def decode_frames(video: bytes, stride: int) -> Iterator[tuple[float, np.ndarray]]:
    """Yield (seconds into the segment, BGR image) for every `stride`-th frame, in order.

    Every frame is decoded, because video frames are stored as changes to earlier ones.
    Only the frames we keep are converted to an image, which is the expensive part to avoid.
    """
    try:
        with av.open(io.BytesIO(video)) as container:
            start_s = None
            for index, frame in enumerate(container.decode(video=0)):
                time_s = frame.time or 0.0
                start_s = time_s if start_s is None else start_s
                if index % stride == 0:
                    yield time_s - start_s, frame.to_ndarray(format="bgr24")
    except av.FFmpegError as error:
        raise StreamError(f"segment can't be decoded: {error}") from error
