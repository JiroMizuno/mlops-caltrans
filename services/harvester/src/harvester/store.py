# Level 2 · Fluent
"""Local spool on disk, drained to S3.

DECISION: every frame goes to disk first. The AWS sign-in on a laptop expires; the
cameras don't wait. A failed upload delays a frame instead of losing it.
"""

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from harvester.sampler import Frame

log = logging.getLogger(__name__)

# v1 adds a second prefix for uncertain detections, so the two samples stay separate.
PREFIX = "baseline"
S3_CONFIG = Config(connect_timeout=5, read_timeout=20, retries={"mode": "standard", "max_attempts": 3})


def object_stem(frame: Frame) -> str:
    """Key without extension. The same path is used in the spool and in S3."""
    at = frame.captured_at
    return f"{PREFIX}/cam={frame.cam_id}/date={at:%Y-%m-%d}/{at:%Y%m%dT%H%M%SZ}_{frame.seq}"


def sidecar(frame: Frame) -> dict[str, Any]:
    """Facts only. Day/night is derived later, so a better rule never needs a re-harvest."""
    return {
        "cam": frame.cam_id,
        "captured_at": frame.captured_at.isoformat(timespec="seconds"),
        "seq": frame.seq,
        "off": frame.offset_s,
        "width": frame.width,
        "height": frame.height,
        "brightness": frame.brightness,
        "sha256": hashlib.sha256(frame.jpeg).hexdigest(),
        "reason": PREFIX,
    }


def save(frame: Frame, spool_dir: Path) -> None:
    """Write the JPEG, then the JSON. A JSON file therefore always means a complete pair."""
    stem = spool_dir / object_stem(frame)
    stem.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(stem.with_suffix(".jpg"), frame.jpeg)
    write_atomic(stem.with_suffix(".json"), json.dumps(sidecar(frame)).encode())


def write_atomic(path: Path, data: bytes) -> None:
    """Rename is atomic, so a crash can't leave a half-written file under the real name."""
    partial = path.with_name(path.name + ".part")
    partial.write_bytes(data)
    os.replace(partial, path)


def drain(spool_dir: Path, bucket: str) -> tuple[int, int]:
    """Upload the backlog, oldest first. Return (uploaded, still pending)."""
    pending = sorted(spool_dir.rglob("*.json"), key=lambda path: path.name)
    uploaded = 0
    try:
        s3 = boto3.client("s3", config=S3_CONFIG)
        for json_path in pending:
            upload_pair(s3, bucket, spool_dir, json_path)
            uploaded += 1
    except (BotoCoreError, ClientError) as error:
        # Stop at the first failure: an expired sign-in would fail for every other file too.
        log.error("upload stopped: %s: %s", type(error).__name__, error)
    return uploaded, len(pending) - uploaded


def upload_pair(s3: Any, bucket: str, spool_dir: Path, json_path: Path) -> None:
    """Upload JPEG then JSON, then delete locally. Safe to repeat: same key, same content."""
    jpeg_path = json_path.with_suffix(".jpg")
    for path, content_type in ((jpeg_path, "image/jpeg"), (json_path, "application/json")):
        key = path.relative_to(spool_dir).as_posix()
        s3.put_object(Bucket=bucket, Key=key, Body=path.read_bytes(), ContentType=content_type)
    # JSON first: a crash here leaves a stray JPEG, not a JSON pointing at a missing file.
    json_path.unlink()
    jpeg_path.unlink()
