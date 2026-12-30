# Level 2 · Fluent
"""Did frames from every camera arrive? Reads S3 only, so it checks the real result.

Usage: AWS_PROFILE=mlops-admin python -m harvester.status --hours 24
Exit code 0 means every camera reached MIN_COVERAGE.
"""

import argparse
import os
import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import boto3

from harvester.config import CAMERAS
from harvester.store import PREFIX

CAMERA_TZ = ZoneInfo("America/Los_Angeles")
MIN_COVERAGE = 0.9  # streams drop now and then; 90% still covers every hour


def main() -> int:
    args = parse_args()
    s3 = boto3.client("s3")
    now = datetime.now(UTC)
    since = now - timedelta(hours=args.hours)
    expected = args.hours * 60 // args.interval
    healthy = True

    print(f"{'camera':<8} {'frames':>9} {'newest':>10} {'longest gap':>12} {'LA hours seen':>14}")
    for camera in CAMERAS:
        times = arrival_times(s3, args.bucket, camera.cam_id, since, now)
        healthy &= len(times) >= MIN_COVERAGE * expected
        print(f"{camera.cam_id:<8} {len(times):>5}/{expected:<3} {describe(times, now)}")
    print("OK" if healthy else f"NOT YET: a camera is under {MIN_COVERAGE:.0%} of the expected frames")
    return 0 if healthy else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--interval", type=int, default=10, help="minutes between runs")
    parser.add_argument("--bucket", default=os.environ.get("HARVEST_BUCKET"), help="default: $HARVEST_BUCKET")
    args = parser.parse_args()
    if not args.bucket:
        parser.error("set HARVEST_BUCKET or pass --bucket")
    return args


def arrival_times(s3: Any, bucket: str, cam_id: str, since: datetime, now: datetime) -> list[datetime]:
    """Capture times of complete frames (those with a JSON file), read from the key names."""
    times = []
    day = since.date()
    while day <= now.date():
        pages = s3.get_paginator("list_objects_v2").paginate(
            Bucket=bucket, Prefix=f"{PREFIX}/cam={cam_id}/date={day:%Y-%m-%d}/")
        keys = (item["Key"] for page in pages for item in page.get("Contents", []))
        stamps = (key.rsplit("/", 1)[1].split("_")[0] for key in keys if key.endswith(".json"))
        times += [datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC) for stamp in stamps]
        day += timedelta(days=1)
    return sorted(t for t in times if t >= since)


def describe(times: list[datetime], now: datetime) -> str:
    if not times:
        return f"{'-':>10} {'-':>12} {'0/24':>14}"
    gaps = [later - earlier for earlier, later in zip(times, [*times[1:], now], strict=True)]
    hours_seen = len({t.astimezone(CAMERA_TZ).hour for t in times})
    return f"{minutes(now - times[-1]):>10} {minutes(max(gaps)):>12} {f'{hours_seen}/24':>14}"


def minutes(delta: timedelta) -> str:
    return f"{delta.total_seconds() / 60:.0f} min"


if __name__ == "__main__":
    sys.exit(main())
