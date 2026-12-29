# Level 2 · Fluent
"""Export YOLO26n to ONNX at each input size the ADR-002 benchmark compares.

Runs on the laptop (needs Ultralytics + PyTorch). The benchmark node only needs
ONNX Runtime, the same as the serving image will.

Usage:
  python scripts/bench/export_onnx.py --weights scripts/yolo26n.pt --out bench_out/onnx
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import onnx
from ultralytics import YOLO

# DECISION: benchmark 16:9 inputs next to the square ones. Every shortlisted camera
# is 16:9, so a square input spends ~40% of its pixels on grey padding.
# Values are (height, width); both must be multiples of the model stride (32).
INPUT_SIZES: list[tuple[int, int]] = [(640, 640), (384, 640), (480, 480), (288, 480)]

NMS_FREE_COLUMNS = 6  # x1, y1, x2, y2, confidence, class


def output_shape(model_path: Path) -> list[int]:
    """Read the first output's shape from the ONNX graph."""
    graph = onnx.load(str(model_path)).graph
    return [d.dim_value for d in graph.output[0].type.tensor_type.shape.dim]


def export_size(weights: Path, size: tuple[int, int], out_dir: Path) -> Path:
    """Export one fixed-size model and check that it has the NMS-free head."""
    height, width = size
    # DECISION: nms=False selects YOLO26's NMS-free head. Recent Ultralytics versions
    # default to the raw (1, 84, N) head, which would leave NMS out of the benchmark
    # and make the fps look better than what the worker will get.
    exported = YOLO(str(weights)).export(format="onnx", imgsz=(height, width), nms=False)

    target = out_dir / f"yolo26n_{height}x{width}.onnx"
    shutil.move(exported, target)

    shape = output_shape(target)
    if shape[-1] != NMS_FREE_COLUMNS:
        raise RuntimeError(f"{target.name}: output {shape} is not the NMS-free head")
    return target


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    models = [export_size(args.weights, size, args.out) for size in INPUT_SIZES]

    manifest = {m.name: {"output": output_shape(m), "sha256": sha256(m)} for m in models}
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
