"""Level 3 · Aware. No network: segments are generated in memory and S3 is a fake."""

import io
import json
from datetime import UTC, datetime
from pathlib import Path

import av
import numpy as np
import pytest
import requests
from botocore.exceptions import ClientError

from harvester import sampler, store
from harvester.config import Camera
from harvester.sampler import Frame, StreamError, decode_middle_frame, newest_segment

PLAYLIST = "#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:100\n#EXTINF:13,\na.ts\n#EXTINF:13,\nb.ts\n#EXTINF:13,\nc.ts\n"


class FakeS3:
    def __init__(self, fail_after: int = 10**6) -> None:
        self.keys: list[str] = []
        self.fail_after = fail_after

    def put_object(self, *, Key: str, **_: object) -> None:
        if len(self.keys) >= self.fail_after:
            raise ClientError({"Error": {"Code": "ExpiredToken", "Message": "expired"}}, "PutObject")
        self.keys.append(Key)


def make_segment(frames: int = 30, fps: int = 15) -> bytes:
    buffer = io.BytesIO()
    with av.open(buffer, "w", format="mpegts") as container:
        stream = container.add_stream("mpeg2video", rate=fps)
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = 320, 192, "yuv420p"
        for i in range(frames):
            picture = np.full((192, 320, 3), i * 8, dtype=np.uint8)
            container.mux(stream.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")))
        container.mux(stream.encode())
    return buffer.getvalue()


def make_frame(seq: int = 1) -> Frame:
    at = datetime(2026, 12, 30, 1, 2, seq, tzinfo=UTC)
    return Frame("d7-98", at, seq, 6.5, 1280, 720, 70.0, b"jpeg-bytes")


def test_newest_segment_counts_from_the_media_sequence() -> None:
    segment = newest_segment(PLAYLIST, "https://host/live/list.m3u8")
    assert (segment.seq, segment.url) == (102, "https://host/live/c.ts")


def test_empty_playlist_is_an_error() -> None:
    with pytest.raises(StreamError):
        newest_segment("#EXTM3U\n", "https://host/list.m3u8")


def test_middle_frame_and_offset() -> None:
    image, offset_s = decode_middle_frame(make_segment(frames=30, fps=15))
    assert image.size == (320, 192)
    assert offset_s == pytest.approx(1.0, abs=0.01)  # frame 15 of 30 at 15 fps


def test_drain_uploads_jpeg_before_json_and_empties_the_spool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s3 = FakeS3()
    monkeypatch.setattr(store.boto3, "client", lambda *_, **__: s3)
    store.save(make_frame(), tmp_path)
    assert store.drain(tmp_path, "bucket") == (1, 0)
    stem = "baseline/cam=d7-98/date=2026-12-30/20261230T010201Z_1"
    assert s3.keys == [f"{stem}.jpg", f"{stem}.json"]
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_failed_upload_keeps_the_frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store.boto3, "client", lambda *_, **__: FakeS3(fail_after=3))
    store.save(make_frame(1), tmp_path)
    store.save(make_frame(2), tmp_path)
    assert store.drain(tmp_path, "bucket") == (1, 1)
    (left,) = tmp_path.rglob("*.json")
    assert json.loads(left.read_text())["seq"] == 2
    assert left.with_suffix(".jpg").exists()


@pytest.mark.parametrize(
    ("statuses", "tries", "succeeds"),
    [([403, 403], 3, True), ([404], 1, False), ([403] * 8, 8, False)],
    ids=["403 is retried", "404 is not", "gives up after eight"],
)
def test_retry_policy(monkeypatch: pytest.MonkeyPatch, statuses: list[int], tries: int, succeeds: bool) -> None:
    answers = iter(statuses)
    calls = []

    def fake_sample_once(camera: Camera) -> Frame:
        calls.append(camera)
        if (status := next(answers, None)) is None:
            return make_frame()
        response = requests.Response()
        response.status_code = status
        raise requests.HTTPError(response=response)

    monkeypatch.setattr(sampler, "sample_once", fake_sample_once)
    monkeypatch.setattr(sampler.time, "sleep", lambda _: None)
    camera = Camera("d7-98", "https://host/playlist.m3u8")
    if succeeds:
        assert sampler.sample(camera) == make_frame()
    else:
        with pytest.raises(requests.HTTPError):
            sampler.sample(camera)
    assert len(calls) == tries
