"""Level 3 · Aware. No model file needed: the detector's arithmetic, the tracker and the
WebSocket server are tested on made-up detections."""

import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from inference.detector import Detections, one_per_vehicle, postprocess, preprocess
from inference.tracker import VehicleTracker
from inference.ws_server import Hub, create_app

CAR, PERSON = 2, 0


def one_car(x: float, confidence: float = 0.9) -> Detections:
    return Detections(np.array([[x, 100.0, x + 60, 140.0]]), np.array([confidence]), np.array([CAR]))


def test_box_survives_the_letterbox() -> None:
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    tensor, letterbox = preprocess(image, 384, 640)
    assert tensor.shape == (1, 3, 384, 640)
    assert (letterbox.scale, letterbox.left, letterbox.top) == (0.5, 0, 12)

    in_model = [100, 62, 200, 112]  # x/2 and y/2 + 12 of the box below
    rows = np.array([[*in_model, 0.8, CAR], [*in_model, 0.9, PERSON], [*in_model, 0.05, CAR]], dtype=np.float32)
    found = postprocess(rows, letterbox, image.shape)
    assert found.boxes.tolist() == [[200, 100, 400, 200]]  # the person and the weak one are gone


def test_one_vehicle_keeps_only_its_best_box() -> None:
    truck, same_truck_as_car = [100, 100, 200, 180], [102, 98, 201, 182]
    car_next_to_it = [190, 100, 290, 180]  # overlaps the truck a little, but is another vehicle
    boxes = np.array([same_truck_as_car, truck, car_next_to_it], dtype=float)
    assert one_per_vehicle(boxes, np.array([0.12, 0.35, 0.3])) == [1, 2]


def test_a_moving_car_keeps_its_id_and_survives_a_weak_frame() -> None:
    tracker = VehicleTracker(fps=7.5)
    ids = []
    for i in range(10):
        confidence = 0.15 if i == 5 else 0.9
        ids += [track.track_id for track in tracker.update(one_car(100 + 8 * i, confidence))]
    assert set(ids) == {0}
    assert len(ids) >= 9  # an ID may need a second frame before it counts


def test_ids_are_never_reused_after_a_reset() -> None:
    tracker = VehicleTracker(fps=7.5)
    first = tracker.update(one_car(100)) or tracker.update(one_car(100))
    tracker.reset()
    second = tracker.update(one_car(100)) or tracker.update(one_car(100))
    assert second[0].track_id > first[0].track_id


def test_no_vehicles_is_fine() -> None:
    nothing = Detections(np.zeros((0, 4)), np.zeros(0), np.zeros(0, dtype=int))
    assert VehicleTracker(fps=7.5).update(nothing) == []


def test_new_visitor_gets_the_history_then_live_messages() -> None:
    hub = Hub()
    with TestClient(create_app(hub, "d7-220", start_worker=lambda: None, is_alive=lambda: True)) as client:
        hub.publish({"seq": 1})
        hub.publish({"seq": 2})
        with client.websocket_connect("/ws/d7-220") as socket:
            assert [socket.receive_json()["seq"] for _ in range(2)] == [1, 2]
            threading.Thread(target=hub.publish, args=({"seq": 3},)).start()
            assert socket.receive_json()["seq"] == 3
        deadline = time.monotonic() + 2
        while hub.clients and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not hub.clients  # the visitor left, so nothing is kept for them


def test_unknown_camera_and_health() -> None:
    alive = [True]
    with TestClient(create_app(Hub(), "d7-220", start_worker=lambda: None, is_alive=lambda: alive[0])) as client:
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/d7-1"):
            pass
        assert client.get("/healthz").status_code == 200
        alive[0] = False
        assert client.get("/healthz").status_code == 503
