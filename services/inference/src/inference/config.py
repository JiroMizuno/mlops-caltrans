# Level 2 · Fluent
"""Settings. Everything that differs between the laptop and the cluster is an env var."""

import os
from dataclasses import dataclass

from trafficml.cameras import Camera, get_camera


@dataclass(frozen=True)
class Settings:
    camera: Camera
    model_version: str  # shown to visitors and written into every message
    model_uri: str
    model_sha256: str
    stride: int  # use every Nth frame: 2 turns 15 fps into 7.5
    threads: int  # ONNX Runtime threads; the node has 2 vCPUs
    port: int

    @classmethod
    def from_env(cls) -> "Settings":
        """Fail at start-up, with the name of the missing variable, not at the first frame."""
        return cls(
            camera=get_camera(os.environ["CAMERA_ID"]),
            model_version=os.environ["MODEL_VERSION"],
            model_uri=os.environ["MODEL_URI"],
            model_sha256=os.environ["MODEL_SHA256"],
            stride=int(os.environ.get("FRAME_STRIDE", "2")),
            threads=int(os.environ.get("INFERENCE_THREADS", "2")),
            port=int(os.environ.get("PORT", "8000")),
        )
