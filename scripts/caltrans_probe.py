"""Probe Caltrans CCTV HLS streams.

For each in-service camera with a streaming URL in a district feed:
  1. fetch the HLS playlist (follows a master playlist to its first variant)
  2. record variant resolution / bandwidth, target duration, and whether
     EXT-X-PROGRAM-DATE-TIME is present
  3. open the stream with OpenCV (FFmpeg backend), read a few seconds,
     measure real resolution + fps (from frame timestamps) and brightness
  4. save one frame per camera and write everything to a CSV

Usage:
  python caltrans_probe.py --district 7 --limit 10
  python caltrans_probe.py --district 4 --limit 20 --search "I-80"
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urljoin

import certifi
import requests

# OpenCV's bundled FFmpeg/OpenSSL looks for CA certificates in a path that
# doesn't exist on Ubuntu/WSL, so every HTTPS stream fails with
# "certificate verify failed". Point it at certifi's bundle (the same one
# requests uses) before cv2 opens anything.
os.environ.setdefault("SSL_CERT_FILE", certifi.where())

import cv2  # noqa: E402  (must come after SSL_CERT_FILE is set)

FEED_URL = "https://cwwp2.dot.ca.gov/data/d{d}/cctv/cctvStatusD{d:02d}.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (portfolio-research; stream probe)"}
HTTP_TIMEOUT = 15


@dataclass
class Camera:
    index: str
    name: str
    route: str
    direction: str
    url: str


@dataclass
class ProbeResult:
    index: str
    name: str
    route: str
    url: str
    playlist_ok: bool = False
    is_master: bool = False
    variant_resolution: str = ""
    variant_bandwidth: str = ""
    variant_frame_rate: str = ""
    target_duration_s: str = ""
    segments_in_playlist: int = 0
    has_program_date_time: bool = False
    video_ok: bool = False
    width: int = 0
    height: int = 0
    fps_reported: float = 0.0
    fps_measured: float = 0.0
    frames_read: int = 0
    mean_brightness: float = 0.0
    error: str = ""
    frame_path: str = field(default="")


# --------------------------------------------------------------------------- feed
def load_cameras(district: int) -> list[Camera]:
    url = FEED_URL.format(d=district)
    resp = requests.get(url, headers=HEADERS, timeout=HTTP_TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()

    records = payload.get("data", [])
    cams: list[Camera] = []
    for rec in records:
        cctv = rec.get("cctv", rec)  # each record is {"cctv": {...}}
        if str(cctv.get("inService", "")).lower() != "true":
            continue
        image = cctv.get("imageData", {}) or {}
        stream = image.get("streamingVideoURL", "")
        if not stream or stream == "Not Reported":
            continue
        loc = cctv.get("location", {}) or {}
        cams.append(
            Camera(
                index=str(cctv.get("index", "")),
                name=loc.get("locationName", "") or image.get("imageDescription", ""),
                route=loc.get("route", ""),
                direction=loc.get("direction", ""),
                url=stream,
            )
        )
    return cams


# ----------------------------------------------------------------------- playlist
_ATTR_RE = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)')


def _attrs(line: str) -> dict[str, str]:
    return {k: v.strip('"') for k, v in _ATTR_RE.findall(line.split(":", 1)[1])}


def probe_playlist(url: str, result: ProbeResult) -> str:
    """Fill playlist fields on `result`; return the media playlist URL."""
    resp = requests.get(url, headers=HEADERS, timeout=HTTP_TIMEOUT)
    text = resp.text
    if "#EXTM3U" not in text:
        snippet = " ".join(text[:80].split())
        raise ValueError(
            f"not an HLS playlist (HTTP {resp.status_code}, "
            f"{resp.headers.get('Content-Type', '?')}): {snippet!r}"
        )

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if any(ln.startswith("#EXT-X-STREAM-INF") for ln in lines):
        result.is_master = True
        for i, ln in enumerate(lines):
            if ln.startswith("#EXT-X-STREAM-INF"):
                a = _attrs(ln)
                result.variant_resolution = a.get("RESOLUTION", "")
                result.variant_bandwidth = a.get("BANDWIDTH", "")
                result.variant_frame_rate = a.get("FRAME-RATE", "")
                media_url = urljoin(url, lines[i + 1])
                break
        text = requests.get(media_url, headers=HEADERS, timeout=HTTP_TIMEOUT).text
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    else:
        media_url = url

    for ln in lines:
        if ln.startswith("#EXT-X-TARGETDURATION"):
            result.target_duration_s = ln.split(":", 1)[1]
        elif ln.startswith("#EXT-X-PROGRAM-DATE-TIME"):
            result.has_program_date_time = True
        elif ln.startswith("#EXTINF"):
            result.segments_in_playlist += 1
    result.playlist_ok = True
    return media_url


# -------------------------------------------------------------------------- video
def probe_video(url: str, result: ProbeResult, seconds: float, frame_dir: Path) -> None:
    params = [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 15000,
        cv2.CAP_PROP_READ_TIMEOUT_MSEC, 15000,
    ]
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG, params)
    if not cap.isOpened():
        raise RuntimeError("OpenCV could not open the stream")

    result.fps_reported = round(cap.get(cv2.CAP_PROP_FPS) or 0.0, 2)
    first_ms = last_ms = None
    saved = False
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        ok, frame = cap.read()
        if not ok:
            break
        result.frames_read += 1
        ms = cap.get(cv2.CAP_PROP_POS_MSEC)
        first_ms = ms if first_ms is None else first_ms
        last_ms = ms
        if not saved:
            result.height, result.width = frame.shape[:2]
            result.mean_brightness = round(float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean()), 1)
            path = frame_dir / f"{result.index or 'cam'}_{result.route}.jpg".replace(" ", "_")
            cv2.imwrite(str(path), frame)
            result.frame_path = str(path)
            saved = True
    cap.release()

    if result.frames_read > 1 and first_ms is not None and last_ms and last_ms > first_ms:
        result.fps_measured = round((result.frames_read - 1) * 1000.0 / (last_ms - first_ms), 2)
    result.video_ok = result.frames_read > 0


# --------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--district", type=int, default=7, help="Caltrans district 1-12 (7 = Los Angeles)")
    ap.add_argument("--limit", type=int, default=10, help="max cameras to probe")
    ap.add_argument("--search", default="", help="only cameras whose name/route contains this text")
    ap.add_argument("--seconds", type=float, default=6.0, help="seconds of video to read per camera")
    ap.add_argument("--out", default="probe_results.csv")
    ap.add_argument("--frames", default="probe_frames")
    args = ap.parse_args()

    frame_dir = Path(args.frames)
    frame_dir.mkdir(parents=True, exist_ok=True)

    cams = load_cameras(args.district)
    if args.search:
        s = args.search.lower()
        cams = [c for c in cams if s in c.name.lower() or s in c.route.lower()]
    print(f"District {args.district}: {len(cams)} in-service cameras with a stream URL; probing {min(len(cams), args.limit)}\n")

    results: list[ProbeResult] = []
    for cam in cams[: args.limit]:
        r = ProbeResult(index=cam.index, name=cam.name, route=cam.route, url=cam.url)
        try:
            media_url = probe_playlist(cam.url, r)
            probe_video(media_url, r, args.seconds, frame_dir)
        except Exception as exc:  # keep going; record the failure
            r.error = f"{type(exc).__name__}: {exc}"[:200]
        results.append(r)

        status = "OK " if r.video_ok else "FAIL"
        print(
            f"[{status}] {r.route:>6} {r.name[:38]:<38} "
            f"{r.width}x{r.height} fps={r.fps_measured or r.fps_reported:<5} "
            f"seg={r.target_duration_s or '?':>2}s PDT={'Y' if r.has_program_date_time else 'N'} "
            f"bright={r.mean_brightness:<5} {r.error}"
        )

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(asdict(results[0]).keys()) if results else ["index"])
        writer.writeheader()
        for r in results:
            writer.writerow(asdict(r))

    ok = sum(r.video_ok for r in results)
    print(f"\n{ok}/{len(results)} streams decoded. CSV -> {args.out}, frames -> {frame_dir}/")


if __name__ == "__main__":
    main()