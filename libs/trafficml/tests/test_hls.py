"""Level 3 · Aware. No network: playlists are strings, segments are generated in memory."""

import io
from collections.abc import Iterator

import av
import numpy as np
import pytest
import requests

from trafficml import hls
from trafficml.hls import Clip, HlsReader, Segment, StreamError, decode_frames, parse_playlist, select_new

URL = "https://host/live/list.m3u8"
PLAYLIST = (
    "#EXTM3U\n#EXT-X-TARGETDURATION:13\n#EXT-X-MEDIA-SEQUENCE:100\n"
    "#EXTINF:13,\na.ts\n#EXTINF:13,\nb.ts\n#EXTINF:13,\nc.ts\n"
)


def segments(*numbers: int) -> list[Segment]:
    return [Segment(number, f"{number}.ts") for number in numbers]


def make_segment(frames: int, fps: int = 15) -> bytes:
    """A short video whose frame number can be read back from its brightness."""
    buffer = io.BytesIO()
    with av.open(buffer, "w", format="mpegts") as container:
        stream = container.add_stream("mpeg2video", rate=fps)
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = 320, 192, "yuv420p"
        for i in range(frames):
            picture = np.full((192, 320, 3), 40 + i * 8, dtype=np.uint8)
            container.mux(stream.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")))
        container.mux(stream.encode())
    return buffer.getvalue()


def test_segments_are_numbered_from_the_media_sequence() -> None:
    playlist = parse_playlist(PLAYLIST, URL)
    assert playlist.segments[-1] == Segment(102, "https://host/live/c.ts")
    assert playlist.target_s == 13


@pytest.mark.parametrize("text", ["", "<html>", "#EXTM3U\n#EXT-X-TARGETDURATION:13\n"])
def test_unusable_playlist_is_an_error(text: str) -> None:
    with pytest.raises(StreamError):
        parse_playlist(text, URL)


@pytest.mark.parametrize(
    ("last_seq", "expected", "after_gap"),
    [
        (None, [10, 11, 12], True),  # first read: visitors are watching the older ones
        (11, [12], False),  # the normal case
        (12, [], False),  # nothing new
        (9, [10, 11, 12], False),  # behind, but the playlist still has everything
        (7, [10, 11, 12], True),  # too far behind: some are gone, and we say so
        (15, [], False),  # another server is a little behind: wait for it
        (5000, [10, 11, 12], True),  # the stream restarted with lower numbers
    ],
)
def test_select_new(last_seq: int | None, expected: list[int], after_gap: bool) -> None:
    fresh, gap = select_new(segments(10, 11, 12), last_seq)
    assert ([segment.seq for segment in fresh], gap) == (expected, after_gap)


def test_every_second_frame_in_order_with_its_offset() -> None:
    frames = list(decode_frames(make_segment(frames=10), stride=2))
    assert [offset for offset, _ in frames] == pytest.approx([0, 2 / 15, 4 / 15, 6 / 15, 8 / 15], abs=0.002)
    brightness = [image.mean() for _, image in frames]
    assert brightness == sorted(brightness)


def test_broken_segment_is_a_stream_error() -> None:
    with pytest.raises(StreamError):
        list(decode_frames(b"not a video", stride=2))


def test_every_failure_moves_on_to_the_next_server(monkeypatch: pytest.MonkeyPatch) -> None:
    refused = requests.Response()
    refused.status_code = 403
    tried: list[str] = []
    pauses: list[float] = []

    def follow(_: HlsReader, address: str) -> Iterator[Clip]:
        tried.append(address)
        if address != "10.0.0.3":
            raise requests.HTTPError(response=refused)
        yield Clip(7, b"", True)
        raise StreamError("stale")

    monkeypatch.setattr(hls, "server_addresses", lambda _: ["10.0.0.1", "10.0.0.2", "10.0.0.3"])
    monkeypatch.setattr(HlsReader, "_follow_one_server", follow)
    monkeypatch.setattr(hls.time, "sleep", pauses.append)

    clips = HlsReader(URL).clips()
    assert next(clips).seq == 7
    assert tried == ["10.0.0.1", "10.0.0.2", "10.0.0.3"]
    assert pauses == [hls.RETRY_PAUSE_S] * 2

    next(clips)  # the good server failed too, so the list starts over
    assert tried[3:] == ["10.0.0.1", "10.0.0.2", "10.0.0.3"]


def test_unreachable_servers_are_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    reader = HlsReader(URL)
    monkeypatch.setattr(hls, "server_addresses", lambda _: ["10.0.0.1", "10.0.0.2", "10.0.0.3"])
    reader.skip_until = {"10.0.0.1": float("inf"), "10.0.0.2": float("inf")}
    assert reader._next_server() == "10.0.0.3"
    reader.skip_until["10.0.0.3"] = float("inf")
    assert reader._next_server() == "10.0.0.1"  # all look dead: better to try than to give up


def test_requests_go_to_the_chosen_server_under_the_real_name(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[requests.PreparedRequest] = []

    def fake_send(_: object, request: requests.PreparedRequest, **__: object) -> requests.Response:
        sent.append(request)
        response = requests.Response()
        response.status_code = 200
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    with hls.open_session(URL, "10.0.0.2") as http:
        http.get(URL)
    assert sent[0].url == "https://10.0.0.2/live/list.m3u8"
    assert sent[0].headers["Host"] == "host"
