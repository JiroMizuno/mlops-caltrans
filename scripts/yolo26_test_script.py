"""Run YOLO26n + BoT-SORT on the shortlisted Caltrans cameras.

Reads stream URLs from probe_results.csv (written by caltrans_probe.py),
shows each camera with tracked vehicles for --seconds, then prints a summary.

Keys: q = next camera, Esc = quit.

Usage:
  python yolo26_cam_test.py                  # all 6 cameras, 30 s each
  python yolo26_cam_test.py --cams 220 --seconds 120
  python yolo26_cam_test.py --stride 2       # 7.5 fps, closer to the CPU worker
"""

import argparse
import csv
import os
import time

import certifi

os.environ.setdefault("SSL_CERT_FILE", certifi.where())  # fix FFmpeg TLS on WSL

import cv2  # noqa: E402
from ultralytics import YOLO  # noqa: E402

SHORTLIST = ["98", "136", "220", "31", "222", "223"]  # served first, then spares
VEHICLES = [2, 3, 5, 7]  # COCO: car, motorcycle, bus, truck


def load_urls(csv_path: str) -> dict[str, tuple[str, str]]:
    with open(csv_path, newline="", encoding="utf-8") as f:
        return {row["index"]: (row["name"], row["url"]) for row in csv.DictReader(f)}


def run_camera(model: YOLO, name: str, url: str, seconds: float, stride: int) -> tuple[float, int, float, bool]:
    """Track one camera, reading every frame in order (no frame dropping).

    Returns (processed fps in video time, unique track ids, mean inference ms, Esc pressed).
    """
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        raise RuntimeError("could not open stream")

    ids: set[int] = set()
    n_read = n_proc = 0
    infer_ms = 0.0
    first_ms = None
    quit_all = False
    t0 = time.monotonic()

    while time.monotonic() - t0 < seconds:
        ok, frame = cap.read()  # blocks until the next frame; never skips
        if not ok:
            break
        n_read += 1
        if n_read % stride:
            continue

        video_ms = cap.get(cv2.CAP_PROP_POS_MSEC)
        first_ms = video_ms if first_ms is None else first_ms
        video_s = max((video_ms - first_ms) / 1000, 1e-6)

        r = model.track(frame, persist=True, tracker="botsort.yaml", classes=VEHICLES,
                        device=0, conf=0.25, verbose=False)[0]
        n_proc += 1
        infer_ms += r.speed["inference"]
        if r.boxes.id is not None:
            ids.update(r.boxes.id.int().tolist())

        img = r.plot()
        cv2.putText(img, f"{name} | {n_proc / video_s:.1f} fps (video time) | "
                         f"{r.speed['inference']:.0f} ms | tracks: {len(ids)}",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        cv2.imshow("YOLO26 Caltrans test", img)

        key = cv2.waitKey(1) & 0xFF
        if key == 27:  # Esc
            quit_all = True
            break
        if key == ord("q"):
            break

    cap.release()
    fps = n_proc / video_s if n_proc > 1 else 0.0
    return fps, len(ids), infer_ms / max(n_proc, 1), quit_all


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cams", nargs="+", default=SHORTLIST, help="camera index numbers")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--stride", type=int, default=1, help="process every Nth frame (2 = 7.5 fps, like production)")
    ap.add_argument("--model", default="yolo26n.pt")
    ap.add_argument("--csv", default="probe_results.csv")
    args = ap.parse_args()

    urls = load_urls(args.csv)
    model = YOLO(args.model)
    summary = []

    for cam in args.cams:
        if cam not in urls:
            print(f"Camera {cam} not in {args.csv}; skipping")
            continue
        name, url = urls[cam]
        print(f"\n▶ {cam}: {name}")
        model.predictor = None  # fresh tracker state per camera
        try:
            fps, n_tracks, ms, quit_all = run_camera(model, name, url, args.seconds, args.stride)
        except Exception as exc:
            print(f"  failed: {exc}")
            summary.append((cam, name, 0.0, 0, 0.0))
            continue
        summary.append((cam, name, fps, n_tracks, ms))
        if quit_all:
            break

    cv2.destroyAllWindows()
    print(f"\n{'cam':>5}  {'name':<40} {'fps':>6} {'infer ms':>9}  tracks")
    for cam, name, fps, n, ms in summary:
        print(f"{cam:>5}  {name[:40]:<40} {fps:6.1f} {ms:9.1f}  {n}")


if __name__ == "__main__":
    main()