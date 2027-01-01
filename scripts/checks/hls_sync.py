# Level 2 · Fluent
"""Can the worker and a visitor's browser agree on which video frame is which?

Several servers answer for Caltrans' one hostname, and nobody chooses which one a browser
gets. The boxes only fit the video if a segment number means the same video on all of them.
This asks every server by itself, compares what they send, and checks that Caltrans allows
web pages to load the stream (the CORS header). It also shows which servers refuse.

Usage: python scripts/checks/hls_sync.py d7-220
"""

import sys
import time

import numpy as np
import requests
from trafficml.cameras import get_camera
from trafficml.hls import (
    StreamError,
    decode_frames,
    describe,
    fetch,
    open_session,
    parse_playlist,
    resolve_media_playlist,
    server_addresses,
)

ATTEMPTS = 20  # per server; a working one can refuse four of five connections
FIRST_FRAME_ONLY = 10**6  # a stride so long that only frame 0 is left
MAX_DIFFERENCE = 2.0  # mean difference in brightness (0-255) between two copies of a frame


def main() -> int:
    camera = get_camera(sys.argv[1])
    working = {}  # server address -> {segment number: its first frame}
    for address in server_addresses(camera.url):
        try:
            frames, page_may_load = visit(camera.url, address)
        except (requests.RequestException, StreamError) as error:
            print(f"server {address}: no video, {describe(error)}")
            continue
        print(f"server {address}: segments {min(frames)}-{max(frames)}, web pages may load it: {page_may_load}")
        if not page_may_load:
            print("FAILED: no Access-Control-Allow-Origin header, so the page can't play this stream")
            return 1
        working[address] = frames
    return verdict(list(working.values()))


def visit(url: str, address: str) -> tuple[dict[int, np.ndarray], bool]:
    """Load from one server what a new visitor would load."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with open_session(url, address) as http:
                http.headers["Origin"] = "https://example.com"
                playlist_url = resolve_media_playlist(http, url)
                response = fetch(http, playlist_url)
                frames = {}
                for segment in parse_playlist(response.text, playlist_url).segments:
                    video = fetch(http, segment.url).content
                    _, frames[segment.seq] = next(decode_frames(video, FIRST_FRAME_ONLY))
                return frames, "Access-Control-Allow-Origin" in response.headers
        except requests.ConnectionError:
            raise  # nobody answers there, so more tries won't help
        except requests.RequestException:
            if attempt == ATTEMPTS:
                raise
            time.sleep(0.5)
    raise AssertionError("unreachable")


def verdict(servers: list[dict[int, np.ndarray]]) -> int:
    """Compare every segment that at least two servers have sent."""
    if not servers:
        print("FAILED: no server gives video for this camera. Try another camera")
        return 1
    if len(servers) == 1:
        print("OK for now: one server gives video, so all visitors get the same numbers. Run this again later")
        return 0

    first_seen: dict[int, np.ndarray] = {}
    compared = different = 0
    for frames in servers:
        for seq, frame in frames.items():
            if seq in first_seen:
                compared += 1
                different += float(np.abs(first_seen[seq].astype(int) - frame).mean()) > MAX_DIFFERENCE
            else:
                first_seen[seq] = frame
    if not compared or different:
        print(f"FAILED: {compared} shared segments, {different} differ. Segment numbers can't be the common clock")
        return 1
    print(f"OK: {len(servers)} servers give video, and all {compared} shared segments match")
    return 0


if __name__ == "__main__":
    sys.exit(main())
