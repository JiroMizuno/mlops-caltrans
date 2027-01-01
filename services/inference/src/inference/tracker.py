# Level 1 · Own it
"""Give each vehicle an ID that stays the same from frame to frame, with ByteTrack.

For every frame, ByteTrack predicts where each known vehicle should be now (Kalman filter),
matches those predictions to the new detections by overlap (IoU), strong detections first
and weak ones second, and starts a new ID for a strong detection that matches nothing.

DECISION: ByteTrack, not BoT-SORT. BoT-SORT is ByteTrack plus camera-motion compensation and
appearance matching, and a fixed camera without Re-ID uses neither. What remains is that it
multiplies overlap by confidence, and a new car must reach 0.3 to get an ID. At night many
cars never do, so they are never shown. The price of ByteTrack: more false boxes.
scripts/bench/compare_trackers.py shows both on a live camera. Look at this again if Re-ID
is added (stretch 5).
"""

from dataclasses import dataclass

import numpy as np
import supervision as sv
from trackers import ByteTrackTracker

from inference.detector import VEHICLE_CLASSES, Detections

STRONG_CONFIDENCE = 0.25  # matched first; weaker detections can only continue an ID
# Enough to start a new ID. Raise it to 0.35 if reflections get IDs; faint cars then start later.
START_CONFIDENCE = 0.25
MIN_OVERLAP = 0.2  # low, because at 7.5 fps a fast car moves far between two frames
FRAMES_TO_CONFIRM = 2  # a one-frame flicker never gets an ID
KEEP_LOST_S = 2.0  # how long a hidden vehicle keeps its ID
LIBRARY_BUFFER_FPS = 30  # the library counts its buffer in frames of a 30 fps video


@dataclass(frozen=True)
class Track:
    track_id: int
    label: str
    confidence: float
    box: np.ndarray  # x1, y1, x2, y2 in pixels


class VehicleTracker:
    def __init__(self, fps: float) -> None:
        self.fps = fps
        self.next_id_base = 0
        self.reset()

    def reset(self) -> None:
        """Forget every vehicle. Called when the video jumps: matching across a jump would
        hand old IDs to other cars.

        DECISION: IDs keep counting up over a reset. The library starts again at 0, and the
        page would then draw a line from the old vehicle 0 to the new one.
        """
        self.id_base = self.next_id_base
        self.tracker = ByteTrackTracker(
            frame_rate=self.fps,
            lost_track_buffer=round(KEEP_LOST_S * LIBRARY_BUFFER_FPS),
            high_conf_det_threshold=STRONG_CONFIDENCE,
            track_activation_threshold=START_CONFIDENCE,
            minimum_iou_threshold=MIN_OVERLAP,
            minimum_consecutive_frames=FRAMES_TO_CONFIRM,
        )

    def update(self, detections: Detections) -> list[Track]:
        """Match this frame's detections and return only the vehicles with a confirmed ID."""
        result = self.tracker.update(
            sv.Detections(
                xyxy=detections.boxes.astype(np.float32),
                confidence=detections.confidences,
                class_id=detections.classes,
            )
        )
        tracks = [
            Track(self.id_base + int(track_id), VEHICLE_CLASSES[int(class_id)], float(confidence), box)
            for box, confidence, class_id, track_id in zip(
                result.xyxy, result.confidence, result.class_id, result.tracker_id, strict=True
            )
            if track_id >= 0  # -1 means "not confirmed yet"
        ]
        self.next_id_base = max([self.next_id_base, *(track.track_id + 1 for track in tracks)])
        return tracks
