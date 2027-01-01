# Live Traffic MLOps

**English** | [日本語](README.ja.md)

This project finds and follows vehicles on a public highway camera in California, live in your browser.

**Live demo:** [traffic.jmizuno.com](https://traffic.jmizuno.com)

[![The demo page: a rainy intersection at night, with numbered boxes around three cars](docs/images/demo.jpg)](https://traffic.jmizuno.com)

The camera is near Los Angeles, so during the afternoon in Japan you'll see night traffic.

## What it's for

The page shows live video with a numbered box around each vehicle it detects. The model behind it is a small pretrained one (YOLO26n), used as it is.

What I'm building is everything around the model: keeping it running, releasing changes safely, and later retraining it and checking that the new version really is better before it goes live.

## How it works

```mermaid
flowchart LR
    cameras["Caltrans<br/>highway cameras"]
    repo["This repository"]
    browser["Your browser"]
    storage[("Storage")]

    subgraph cluster["Kubernetes cluster on AWS"]
        detector["Detector"]
        web["Web page"]
        harvester["Harvester"]
    end

    cameras -- "video" --> browser
    cameras -- "video" --> detector
    cameras -- "video" --> harvester
    detector -- "boxes" --> browser
    web -- "page" --> browser
    harvester -- "still frames" --> storage
    repo -- "automatic deploy" --> cluster
```

1. **Detect:** the detector reads the camera stream, finds the vehicles and follows each one from frame to frame.
2. **Show:** your browser gets the video straight from Caltrans, California's transportation department. This project sends only the boxes, and the page draws them over the video.
3. **Collect:** every 10 minutes, the harvester saves one frame from each of six cameras. These frames will be used to test future models.
4. **Deploy:** when a code change is merged, it is tested, built and rolled out automatically. A new model is not: it will have to pass a quality check first.

## Status (January 2027)

**Working now**

- Public demo with one camera
- Automatic deploys for code
- Frame collection from six cameras

**Next**

- A hand-checked test set, with day and night measured separately
- Retraining, where a new model goes live only if it beats the current one
- Monitoring and stricter security rules

## What's in this repository

| Folder | Contents |
|---|---|
| `services/` | The three programs: detector (`inference`), `harvester` and `web` |
| `libs/` | Python code the programs share |
| `infra/` | The AWS setup, written in Terraform |
| `gitops/`, `charts/` | What runs in the cluster. ArgoCD keeps the cluster in line with it |
| `.github/` | Tests, builds and automatic deploys |
| `scripts/` | Benchmarks, checks and deploy helpers |
| `docs/` | Design decisions and benchmark results |

## About

This is a personal project. Caltrans doesn't run it and isn't affiliated with it.

License: [AGPL-3.0](LICENSE)
