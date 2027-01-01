# Level 3 · Aware
"""Each test builds a tiny Git repo with two services. Only `web` uses the shared library."""

import subprocess
from pathlib import Path

import image_tags
import pytest

TAGS = """# a comment that must survive
images:
  harvester:
    repository: traffic-mlops/harvester
    tag: sha-none
  web:
    repository: traffic-mlops/web
    tag: sha-none # and this one
"""
WEB_DOCKERFILE = """FROM python:3.11
ADD --checksum=sha256:abc \\
    https://example.com/hls.tgz /tmp/
COPY libs/shared ./libs/shared
COPY --chown=1:1 services/web/src ./src
COPY --from=build /out /out
"""


def commit(files: dict[str, str]) -> str:
    """Write these files, commit everything and return the SHA."""
    for name, text in files.items():
        Path(name).parent.mkdir(parents=True, exist_ok=True)
        Path(name).write_text(text)
    subprocess.run(["git", "add", "-A"], check=True)
    subprocess.run(["git", "commit", "-qm", "x", "--allow-empty"], check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


def deploy(harvester: str, web: str) -> None:
    """Commit a tag file that says these two commits are running."""
    text = image_tags.replace_tags(TAGS, {"harvester": f"sha-{harvester}", "web": f"sha-{web}"})
    commit({image_tags.TAGS_FILE: text})


@pytest.fixture
def first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A repo whose first commit is deployed for both services. Returns that commit."""
    monkeypatch.chdir(tmp_path)
    for name, value in {"AUTHOR": "test", "COMMITTER": "test"}.items():
        monkeypatch.setenv(f"GIT_{name}_NAME", value)
        monkeypatch.setenv(f"GIT_{name}_EMAIL", value)
    subprocess.run(["git", "init", "-q"], check=True)
    sha = commit(
        {
            ".dockerignore": "*",
            "libs/shared/a.py": "1",
            "services/harvester/Dockerfile": "FROM python:3.11\nCOPY services/harvester/src ./src\n",
            "services/harvester/src/a.py": "1",
            "services/web/Dockerfile": WEB_DOCKERFILE,
            "services/web/src/a.py": "1",
            "services/web/tests/test_a.py": "1",
        }
    )
    deploy(sha, sha)
    return sha


def plan(ref: str = "HEAD") -> list[str]:
    return image_tags.plan(ref, tags_from="HEAD")


def test_only_the_tag_changes() -> None:
    new = image_tags.replace_tags(TAGS, {"web": "sha-new"})
    assert new == TAGS.replace("tag: sha-none # and", "tag: sha-new # and")
    assert image_tags.read_tags(new) == {"harvester": "sha-none", "web": "sha-new"}


def test_downloads_and_build_stages_are_not_repo_paths() -> None:
    assert image_tags.copied_paths(WEB_DOCKERFILE) == ["libs/shared", "services/web/src"]


@pytest.mark.parametrize(("path", "expected"), [
    ("libs/shared/a.py", ["web"]),  # the harvester doesn't copy it
    ("services/harvester/src/new.py", ["harvester"]),
    ("services/web/Dockerfile", ["web"]),
    (".dockerignore", ["harvester", "web"]),
    ("services/web/tests/test_a.py", []),  # tests don't ship
    ("README.md", []),
])  # fmt: skip
def test_a_change_builds_only_what_ships_it(first: str, path: str, expected: list[str]) -> None:
    text = WEB_DOCKERFILE + "USER 1\n" if path.endswith("Dockerfile") else "2"
    commit({path: text})
    assert plan() == expected


def test_rerunning_an_old_commit_deploys_nothing(first: str) -> None:
    newer = commit({"services/web/src/a.py": "2"})
    deploy(first, newer)
    assert plan(first) == []
    assert image_tags.write(["web"], first) == []


def test_a_quick_revert_is_deployed(first: str) -> None:
    bad = commit({"services/web/src/a.py": "bad"})
    commit({"services/web/src/a.py": "1"})
    deploy(first, bad)
    assert plan() == ["web"]


def test_a_missed_deploy_is_picked_up_by_the_next_merge(first: str) -> None:
    commit({"services/web/src/a.py": "2"})
    commit({"README.md": "unrelated"})
    assert plan() == ["web"]


def test_a_new_service_is_built_but_not_written(first: str) -> None:
    sha = commit({"services/api/Dockerfile": "FROM python:3.11\n"})
    assert plan() == ["api"]
    assert image_tags.write(["api"], sha) == []
