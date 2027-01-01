# Level 1 · Own it
"""One image in, vehicles out: YOLO26n on ONNX Runtime, CPU only (ADR-002)."""

from dataclasses import dataclass

import cv2
import numpy as np
import onnxruntime as ort

VEHICLE_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}  # COCO numbers and names
# DECISION: 0.1, far below what we would show. The tracker uses weak detections to keep a
# vehicle's ID when it is half hidden. The tracker decides what is shown, not this number.
MIN_CONFIDENCE = 0.1
PAD_VALUE = 114  # the grey that YOLO was trained with
NMS_FREE_COLUMNS = 6  # x1, y1, x2, y2, confidence, class


@dataclass(frozen=True)
class Detections:
    """Parallel arrays, one row per vehicle. Boxes are in pixels of the original image."""

    boxes: np.ndarray  # (N, 4): x1, y1, x2, y2
    confidences: np.ndarray  # (N,)
    classes: np.ndarray  # (N,): COCO class numbers


@dataclass(frozen=True)
class Letterbox:
    """How an image was scaled and padded, so that boxes can be mapped back."""

    scale: float
    left: int
    top: int


class Detector:
    def __init__(self, model: bytes, threads: int) -> None:
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        # DECISION: idle threads sleep instead of spinning. Measured on 2 arm64 cores: the same
        # 52 ms per frame with 7% less CPU, which the harvester on this node can use.
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(model, options, providers=["CPUExecutionProvider"])

        model_input, model_output = self.session.get_inputs()[0], self.session.get_outputs()[0]
        self.input_name = model_input.name
        self.height, self.width = model_input.shape[2:]
        # An export without nms=False has another output layout and would give nonsense boxes.
        if model_output.shape[-1] != NMS_FREE_COLUMNS:
            raise ValueError(f"model output {model_output.shape} is not the NMS-free head")

    def detect(self, image: np.ndarray) -> Detections:
        tensor, letterbox = preprocess(image, self.height, self.width)
        rows = self.session.run(None, {self.input_name: tensor})[0][0]
        return postprocess(rows, letterbox, image.shape)


def preprocess(image: np.ndarray, height: int, width: int) -> tuple[np.ndarray, Letterbox]:
    """Resize without distortion, pad the rest with grey, and reorder for the model:
    BGR rows of pixels (0-255) become three RGB planes (0-1).
    """
    source_h, source_w = image.shape[:2]
    scale = min(width / source_w, height / source_h)
    new_w, new_h = round(source_w * scale), round(source_h * scale)
    top, left = (height - new_h) // 2, (width - new_w) // 2

    canvas = np.full((height, width, 3), PAD_VALUE, dtype=np.uint8)
    canvas[top : top + new_h, left : left + new_w] = cv2.resize(image, (new_w, new_h))
    planes = canvas[:, :, ::-1].transpose(2, 0, 1)
    tensor = np.ascontiguousarray(planes, dtype=np.float32)[None] / 255.0
    return tensor, Letterbox(scale, left, top)


def postprocess(rows: np.ndarray, letterbox: Letterbox, image_shape: tuple[int, ...]) -> Detections:
    """Keep vehicles and undo the letterbox. There is no NMS step: YOLO26's head already
    returns one row per object.
    """
    is_vehicle = np.isin(rows[:, 5], list(VEHICLE_CLASSES))
    rows = rows[is_vehicle & (rows[:, 4] >= MIN_CONFIDENCE)]

    height, width = image_shape[:2]
    boxes = (rows[:, :4] - [letterbox.left, letterbox.top] * 2) / letterbox.scale
    boxes = boxes.clip(min=0, max=[width, height] * 2)
    return Detections(boxes, rows[:, 4], rows[:, 5].astype(int))
