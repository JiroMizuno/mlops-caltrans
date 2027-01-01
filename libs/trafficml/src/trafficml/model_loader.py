# Level 1 · Own it
"""Load exactly the model that Git asked for.

gitops/serving/model-version.yaml names a file in S3 and its sha256. The hash is what makes
Git the source of truth: whoever can write to the bucket still can't change what is served.
"""

import hashlib
import logging
from pathlib import Path
from urllib.parse import urlparse

import boto3
from botocore.config import Config

log = logging.getLogger(__name__)

S3_CONFIG = Config(connect_timeout=5, read_timeout=30, retries={"mode": "standard", "max_attempts": 5})


class ModelIntegrityError(Exception):
    """The file exists, but it isn't the model that was approved."""


def load_model(uri: str, expected_sha256: str) -> bytes:
    """Return the verified model file. `uri` is s3://bucket/key, or a local path on the laptop.

    DECISION: the model stays in memory and is never written to disk. The bytes that were
    checked are the bytes that get loaded, so nothing can swap the file in between, and the
    container needs no writable folder for it. The file is about 10 MB.
    """
    data = read(uri)
    actual_sha256 = hashlib.sha256(data).hexdigest()
    if actual_sha256 != expected_sha256.lower():
        # DECISION: refuse to start. During a rollout the old pod then keeps serving, because
        # the new one never becomes ready.
        raise ModelIntegrityError(f"{uri}: expected sha256 {expected_sha256}, got {actual_sha256}")
    log.info("model verified uri=%s bytes=%d sha256=%s", uri, len(data), actual_sha256[:12])
    return data


def read(uri: str) -> bytes:
    if not uri.startswith("s3://"):
        return Path(uri).read_bytes()
    location = urlparse(uri)
    s3 = boto3.client("s3", config=S3_CONFIG)
    return s3.get_object(Bucket=location.netloc, Key=location.path.lstrip("/"))["Body"].read()
