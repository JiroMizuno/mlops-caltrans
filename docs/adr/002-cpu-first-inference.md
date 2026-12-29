# ADR-002: CPU-first inference with YOLO26n on ONNX Runtime

- Status: Accepted (2026-11-27). Benchmark, input size and node type added 2026-12-29.
- Deciders: Jiro

## Context
Inference runs all day, so its node dominates the running cost. The budget is $100/month.
A c7g.large spot node (2 Graviton3 vCPUs) costs about $33/month at $0.0446/hour; an
always-on GPU node does not fit. The MVP serves 3 cameras at 5-10 fps each.

## Measurement
c7g.large spot, ap-northeast-1, ONNX Runtime 1.32.0, 21 saved camera frames, 90 s per row.
Raw data: `docs/results/onnx_bench_c7g.json`. Method: `scripts/bench/bench_onnx.py`.

| Input (h x w) | 1 worker x 2 threads | 2 workers x 1 thread | Inference p50 (1x2 / 2x1) | Vehicles found |
|---|---|---|---|---|
| 288x480 | 29.9 fps | 32.6 fps | 32.6 / 60.5 ms | 14 |
| 384x640 | 17.7 fps | 18.5 fps | 55.5 / 106.7 ms | 18 |
| 480x480 | 18.3 fps | 19.6 fps | 53.5 / 100.9 ms | 13 |
| 640x640 | 10.7 fps | 11.0 fps | 92.0 / 179.5 ms | 21 |

- fps is the node total for preprocessing + inference, fp32.
- bf16 changed neither speed nor detections, so it stays off.
- "Vehicles found" is a sanity check on 21 frames, not an accuracy score.

Fps per camera, if 60% of the CPU is available for inference (an estimate until worker v0
runs; the rest is for decoding, tracking, the harvester and monitoring):

| Input | 1 camera | 2 cameras | 3 cameras |
|---|---|---|---|
| 288x480 | 19.6 | 9.8 | 6.5 |
| 384x640 | 11.1 | 5.6 | 3.7 |

## Decision
Serve YOLO26n at 384x640 (height x width), fp32, on one c7g.large spot node. M1 serves
1 camera at 7.5 fps (every 2nd frame).

Alternatives considered:
- **c7a.large (x86):** $0.064-0.073/hour against $0.0446 for c7g.large (spot, 2026-12-29).
  Even the cheapest zone would bring the plan to about $101/month, over the $100 budget.
  Rejected on price; not benchmarked.
- **288x480:** fast enough for 3 cameras at 5 fps, but found 14 vehicles against 18.
- **480x480:** about 6% faster than 384x640, but spends pixels on padding because the
  cameras are 16:9, and found 13 vehicles.
- **640x640:** found the most vehicles (21), but cannot hold 7.5 fps on 1 camera.

## Consequences
+ No GPU in the serving path; the spot node stays inside the budget.
- 3 cameras would get about 3.7 fps each, below the planned 5-10 fps. The number of served
  cameras is decided after worker v0 shows the real CPU share.
- Input size is provisional. Accuracy, especially for distant and night vehicles, is
  measured on test set v1, and this ADR is updated if the choice changes.
- To serve 3 cameras at 5 fps or more: drop to 288x480, or use GPU burst (stretch 1).
