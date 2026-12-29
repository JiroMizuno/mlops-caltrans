# Level 2 · Fluent
"""Measure YOLO26n ONNX speed on the serving hardware, for ADR-002.

Times preprocessing + inference on real camera frames, one configuration at a time:
every model x worker layout x precision. Every fps figure is the total for the node.
Needs only onnxruntime, numpy and OpenCV.

Usage:
  python bench_onnx.py --models onnx --frames frames --label c7g.large --out results.json
"""

import argparse
import json
import platform
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

# (worker processes, ONNX Runtime threads per worker). Both fill the 2 vCPUs of a c7g.large.
# DECISION: test both. Three cameras can share one 2-thread worker or be spread over
# 1-thread workers, and threads inside one small model rarely scale perfectly.
LAYOUTS: list[tuple[int, int]] = [(1, 2), (2, 1)]

WARMUP_RUNS = 20
VEHICLE_CLASSES = (2, 3, 5, 7)  # COCO: car, motorcycle, bus, truck
MIN_CONFIDENCE = 0.25
PAD_VALUE = 114  # the grey Ultralytics pads with in training

CAMERA_FPS = 7.5  # plan §7: 15 fps streams read with stride 2
# DECISION: only 60% of the node is counted as available for inference. The rest covers
# video decoding, BoT-SORT, WebSocket, the harvester and Prometheus. This is an
# assumption until worker v0 runs; replace it with a measured value then.
INFERENCE_CPU_SHARE = 0.6

BF16_OPTION = "mlas.enable_gemm_fastmath_arm64_bfloat16"


def load_frames(folder: Path) -> list[np.ndarray]:
    """Decode the sample frames up front so disk and JPEG time stay out of the result."""
    paths = sorted(p for p in folder.iterdir() if p.suffix.lower() in {".jpg", ".png"})
    frames = [frame for p in paths if (frame := cv2.imread(str(p))) is not None]
    if not frames:
        raise FileNotFoundError(f"no readable .jpg or .png frames in {folder}")
    return frames


def cpu_has_bf16() -> bool:
    cpuinfo = Path("/proc/cpuinfo")
    return cpuinfo.exists() and "bf16" in cpuinfo.read_text().split()


def create_session(model: Path, threads: int, bf16: bool) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    if bf16:
        # Graviton3 only: runs matrix multiplies in bfloat16. Off by default in ORT.
        options.add_session_config_entry(BF16_OPTION, "1")
    return ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])


def preprocess(frame: np.ndarray, height: int, width: int) -> np.ndarray:
    """Letterbox to the model input, then BGR HWC uint8 -> RGB NCHW float32 in [0, 1]."""
    src_h, src_w = frame.shape[:2]
    scale = min(width / src_w, height / src_h)
    new_w, new_h = round(src_w * scale), round(src_h * scale)
    top, left = (height - new_h) // 2, (width - new_w) // 2

    canvas = np.full((height, width, 3), PAD_VALUE, dtype=np.uint8)
    canvas[top : top + new_h, left : left + new_w] = cv2.resize(frame, (new_w, new_h))

    rgb = canvas[:, :, ::-1].transpose(2, 0, 1)
    return np.ascontiguousarray(rgb, dtype=np.float32)[None] / 255.0


def count_vehicles(session: ort.InferenceSession, frames: list[np.ndarray]) -> int:
    """Vehicles found across the sample frames: a sanity check, not an accuracy score."""
    model_input = session.get_inputs()[0]
    _, _, height, width = model_input.shape
    total = 0
    for frame in frames:
        output = session.run(None, {model_input.name: preprocess(frame, height, width)})[0][0]
        confident = output[:, 4] >= MIN_CONFIDENCE
        total += int((confident & np.isin(output[:, 5], VEHICLE_CLASSES)).sum())
    return total


def time_loop(
    session: ort.InferenceSession, frames: list[np.ndarray], seconds: float
) -> tuple[np.ndarray, np.ndarray]:
    """Run back-to-back for `seconds`; return per-frame preprocess and inference times (ms)."""
    model_input = session.get_inputs()[0]
    _, _, height, width = model_input.shape
    pre_ms: list[float] = []
    infer_ms: list[float] = []

    for i in range(WARMUP_RUNS):  # first runs allocate memory and would skew p95
        session.run(None, {model_input.name: preprocess(frames[i % len(frames)], height, width)})

    deadline = time.perf_counter() + seconds
    i = 0
    while time.perf_counter() < deadline:
        t0 = time.perf_counter()
        tensor = preprocess(frames[i % len(frames)], height, width)
        t1 = time.perf_counter()
        session.run(None, {model_input.name: tensor})
        t2 = time.perf_counter()
        pre_ms.append((t1 - t0) * 1000)
        infer_ms.append((t2 - t1) * 1000)
        i += 1
    return np.array(pre_ms), np.array(infer_ms)


def run_worker(
    model: Path, threads: int, bf16: bool, frames: list[np.ndarray], seconds: float
) -> tuple[np.ndarray, np.ndarray]:
    """One worker process: its own session, like one inference pod would have."""
    cv2.setNumThreads(1)  # keep OpenCV from competing with ONNX Runtime for cores
    return time_loop(create_session(model, threads, bf16), frames, seconds)


def benchmark(
    model: Path, workers: int, threads: int, bf16: bool, frames: list[np.ndarray], seconds: float
) -> dict:
    """Measure one configuration and turn it into node fps and a camera count."""
    # DECISION: spawn, not Linux's default fork. The parent already holds ONNX Runtime
    # threads after the first configuration, and forking a threaded process deadlocks.
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        jobs = [
            pool.submit(run_worker, model, threads, bf16, frames, seconds) for _ in range(workers)
        ]
        timings = [job.result() for job in jobs]

    node_fps = sum(1000 / float((pre + infer).mean()) for pre, infer in timings)
    pre_ms = np.concatenate([pre for pre, _ in timings])
    infer_ms = np.concatenate([infer for _, infer in timings])
    return {
        "model": model.stem,
        "workers x threads": f"{workers} x {threads}",
        "precision": "bf16" if bf16 else "fp32",
        "pre_p50_ms": round(float(np.percentile(pre_ms, 50)), 1),
        "infer_p50_ms": round(float(np.percentile(infer_ms, 50)), 1),
        "infer_p95_ms": round(float(np.percentile(infer_ms, 95)), 1),
        "node_fps": round(node_fps, 1),
        "cameras": round(node_fps * INFERENCE_CPU_SHARE / CAMERA_FPS, 1),
        "vehicles_found": count_vehicles(create_session(model, threads, bf16), frames),
    }


def print_row(result: dict) -> None:
    """One Markdown table row, ready to paste into the ADR."""
    print("| " + " | ".join(str(v) for v in result.values()) + " |", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True, help="folder of .onnx files")
    parser.add_argument("--frames", type=Path, required=True, help="folder of camera frames")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--label", required=True, help="where this ran, e.g. c7g.large")
    parser.add_argument("--seconds", type=float, default=90, help="per configuration")
    args = parser.parse_args()

    frames = load_frames(args.frames)
    models = sorted(args.models.glob("*.onnx"))
    precisions = [False, True] if cpu_has_bf16() else [False]
    print(
        f"{args.label} · {platform.machine()} · onnxruntime {ort.__version__} · "
        f"{len(frames)} frames · bf16 {'on' if True in precisions else 'not supported'}\n"
    )

    results: list[dict] = []
    for model in models:
        for workers, threads in LAYOUTS:
            for bf16 in precisions:
                result = benchmark(model, workers, threads, bf16, frames, args.seconds)
                if not results:
                    print("| " + " | ".join(result) + " |")
                    print("|" + "---|" * len(result))
                results.append(result)
                print_row(result)

    report = {
        "label": args.label,
        "machine": platform.machine(),
        "onnxruntime": ort.__version__,
        "seconds_per_config": args.seconds,
        "results": results,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
