"""Level 3 · Aware."""

import re

from fastapi.testclient import TestClient
from trafficml.cameras import get_camera
from web.main import STATIC_DIR, create_app

CAMERA = get_camera("d7-220")


def test_page_and_camera_are_served() -> None:
    client = TestClient(create_app(CAMERA))
    page = client.get("/")
    assert page.status_code == 200
    assert "/app.js" in page.text
    assert client.get("/api/camera").json() == {
        "id": "d7-220",
        "name": CAMERA.name,
        "stream": CAMERA.url,
        "ws": "/ws/d7-220",
    }


def test_page_may_only_contact_us_and_caltrans() -> None:
    policy = TestClient(create_app(CAMERA)).get("/").headers["content-security-policy"]
    assert "connect-src 'self' https://wzmedia.dot.ca.gov;" in policy


def test_browsers_check_for_new_code() -> None:
    assert TestClient(create_app(CAMERA)).get("/app.js").headers["cache-control"] == "no-cache"


def test_every_text_exists_in_both_languages() -> None:
    words = (STATIC_DIR / "i18n.js").read_text(encoding="utf-8").split("const STORAGE_KEY")[0]
    english, japanese = (set(re.findall(r"^    (\w+):", part, re.MULTILINE)) for part in words.split("\n  ja: {"))
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    used = set(re.findall(r'data-text="(\w+)"', page)) | set(re.findall(r'say\((?:moment \? "" : )?"(\w+)"\)', script))
    assert len(used) >= 12
    assert used <= english
    assert english == japanese
