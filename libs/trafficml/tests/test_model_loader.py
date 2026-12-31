"""Level 3 · Aware. S3 is a fake."""

import hashlib
import io
from pathlib import Path

import pytest

from trafficml import model_loader
from trafficml.model_loader import ModelIntegrityError, load_model

MODEL = b"pretend this is a model"
SHA256 = hashlib.sha256(MODEL).hexdigest()


class FakeS3:
    def get_object(self, *, Bucket: str, Key: str) -> dict[str, io.BytesIO]:
        assert (Bucket, Key) == ("bucket", "models/candidates/v1/model.onnx")
        return {"Body": io.BytesIO(MODEL)}


def test_loads_from_s3_when_the_hash_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model_loader.boto3, "client", lambda *_, **__: FakeS3())
    assert load_model("s3://bucket/models/candidates/v1/model.onnx", SHA256) == MODEL


def test_refuses_a_changed_model(tmp_path: Path) -> None:
    path = tmp_path / "model.onnx"
    path.write_bytes(MODEL + b"!")
    with pytest.raises(ModelIntegrityError):
        load_model(str(path), SHA256)
