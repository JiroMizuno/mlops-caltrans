# Level 2 · Fluent
"""Which tracker follows vehicles better on our own camera: BoT-SORT or ByteTrack?

Reads a few live segments, detects once, and gives both trackers exactly the same
detections, so every difference comes from the tracker. No video is saved.

Nobody has labelled the true identities, and more IDs can mean two opposite things: cars
that lose their ID, or cars that the other tracker never showed. Both trackers draw on the
same detections, so the script can count the second kind: IDs that never share a detection with
the other tracker. It saves a picture of each, because only eyes can say what they are.

Usage: python scripts/bench/compare_trackers.py [segments]   (default 4, about 40 s of video)
Needs the variables from part 2: CAMERA_ID, MODEL_URI, MODEL_SHA256, MODEL_VERSION.
"""

import sys
from collections import Counter
from collections.abc import Iterator
from itertools import islice
from pathlib import Path

import cv2
import numpy as np
import supervision as sv
from inference.config import Settings
from inference.detector import Detections, Detector
from trackers import BoTSORTTracker, ByteTrackTracker
from trafficml.hls import HlsReader, decode_frames
from trafficml.model_loader import load_model

FPS = 7.5
STRONG = 0.25
SHORT_TRACK_FRAMES = 8  # about one second
SHARED = {
    "frame_rate": FPS,
    "lost_track_buffer": 60,  # 2 seconds, counted in frames of a 30 fps video
    "high_conf_det_threshold": STRONG,
    "track_activation_threshold": STRONG,
    "minimum_consecutive_frames": 2,
}
PICTURES = Path("bench_out/only_bytetrack.jpg")  # bench_out/ is ignored by Git
TILE_W, TILE_H, TILES_PER_ROW = 220, 165, 6

# (frame number, detection number) -> the ID drawn there
Shown = dict[tuple[int, int], int]


def main() -> None:
    segments = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    bot: Shown = {}
    byte: Shown = {}
    tiles: dict[int, tuple[float, np.ndarray]] = {}  # ByteTrack ID -> its clearest picture
    bot_sort = BoTSORTTracker(
        **SHARED, minimum_iou_threshold_first_assoc=0.2, minimum_iou_threshold_second_assoc=0.5, enable_cmc=False
    )
    byte_track = ByteTrackTracker(**SHARED, minimum_iou_threshold=0.2)

    frames = strong = 0
    for image, found in detect_live(segments):
        bot |= follow(bot_sort, found, frames)
        new = follow(byte_track, found, frames)
        byte |= new
        keep_clearest(tiles, image, found, new)
        frames += 1
        strong += int((found.confidences >= STRONG).sum())

    print(f"{frames} frames, {strong} strong detections")
    print_table({"BoT-SORT": bot, "ByteTrack": byte})
    print_difference(bot, byte)
    save_pictures([tiles[track_id][1] for track_id in only_in(byte, bot)])


def detect_live(segments: int) -> Iterator[tuple[np.ndarray, Detections]]:
    settings = Settings.from_env()
    detector = Detector(load_model(settings.model_uri, settings.model_sha256), settings.threads)
    for clip in islice(HlsReader(settings.camera.url).clips(), segments):
        print(f"segment {clip.seq}")
        for _, image in decode_frames(clip.video, settings.stride):
            yield image, detector.detect(image)


def follow(tracker: BoTSORTTracker | ByteTrackTracker, found: Detections, frame: int) -> Shown:
    """Update one tracker and return which detections of this frame got a confirmed ID."""
    numbers = np.arange(len(found.boxes))
    result = tracker.update(
        sv.Detections(found.boxes.astype(np.float32), None, found.confidences, found.classes, data={"number": numbers})
    )
    if not len(result):
        return {}
    pairs = zip(result.data["number"], result.tracker_id, strict=True)
    return {(frame, int(number)): int(track_id) for number, track_id in pairs if track_id >= 0}


def only_in(mine: Shown, other: Shown) -> list[int]:
    """My IDs that never share a detection with the other tracker, so it never showed that object."""
    shared = {track_id for where, track_id in mine.items() if where in other}
    return sorted(set(mine.values()) - shared)


def print_table(results: dict[str, Shown]) -> None:
    print(f"{'':10s} {'IDs':>5s} {'under 1 s':>10s} {'longest':>8s} {'boxes shown':>12s}")
    for name, shown in results.items():
        frames_per_id = Counter(shown.values())
        short = sum(count < SHORT_TRACK_FRAMES for count in frames_per_id.values())
        longest = max(frames_per_id.values(), default=0)
        print(f"{name:10s} {len(frames_per_id):5d} {short:10d} {longest:8d} {len(shown):12d}")


def print_difference(bot: Shown, byte: Shown) -> None:
    print(f"\n{len(only_in(byte, bot))} ByteTrack IDs are on something that BoT-SORT never showed")
    print(f"{len(only_in(bot, byte))} BoT-SORT IDs are on something that ByteTrack never showed")


def keep_clearest(
    tiles: dict[int, tuple[float, np.ndarray]], image: np.ndarray, found: Detections, shown: Shown
) -> None:
    """Keep one picture per ID, from the frame where the detector was most certain."""
    for (_, number), track_id in shown.items():
        confidence = float(found.confidences[number])
        if confidence > tiles.get(track_id, (0.0, image))[0]:
            tiles[track_id] = confidence, cut_out(image, found.boxes[number], f"{track_id}: {confidence:.2f}")


def cut_out(image: np.ndarray, box: np.ndarray, label: str) -> np.ndarray:
    """The object with as much again around it, because a tight crop is hard to recognise."""
    x1, y1, x2, y2 = box
    center, half_w = ((x1 + x2) / 2, (y1 + y2) / 2), max(x2 - x1, (y2 - y1) * TILE_W / TILE_H, 30)
    scale = TILE_W / (2 * half_w)
    move = np.array([[scale, 0, TILE_W / 2 - scale * center[0]], [0, scale, TILE_H / 2 - scale * center[1]]])
    tile = cv2.warpAffine(image, move, (TILE_W, TILE_H))
    corners = [(int(scale * x + move[0, 2]), int(scale * y + move[1, 2])) for x, y in ((x1, y1), (x2, y2))]
    cv2.rectangle(tile, *corners, (0, 210, 255), 1)
    cv2.putText(tile, label, (5, 16), 0, 0.5, (0, 210, 255), 1)
    return tile


def save_pictures(tiles: list[np.ndarray]) -> None:
    if not tiles:
        return
    empty = np.zeros_like(tiles[0])
    tiles = tiles + [empty] * (-len(tiles) % TILES_PER_ROW)
    rows = [np.hstack(tiles[i : i + TILES_PER_ROW]) for i in range(0, len(tiles), TILES_PER_ROW)]
    PICTURES.parent.mkdir(exist_ok=True)
    cv2.imwrite(str(PICTURES), np.vstack(rows))
    print(f"\nPictures of the first group: {PICTURES}\nAre they vehicles or reflections?")


if __name__ == "__main__":
    main()
