# Level 2 · Fluent
"""Bring the edited image-tags.yaml onto main through a pull request that merges itself.

Run by the deploy job in ci.yml, after image_tags.py has changed the file. The pull request
gets the same required checks as one from a person. The job waits for the merge, so a green
run on main means "the new tag is on main", and a red one means "nothing was deployed".
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from image_tags import TAGS_FILE, file_at, read_tags

BRANCH = "deploy/image-tags"  # DECISION: one fixed name, so there is never more than one open
WAIT_MINUTES = 15
POLL_SECONDS = 10


def run(*command: str) -> str:
    """Run a command and return its output. Stop the job with its error message if it fails."""
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"FAILED: {' '.join(command[:3])}: {result.stderr.strip()}")
    return result.stdout.strip()


def changed_services() -> list[str]:
    """Return the services whose tag in the checked-out file differs from the one on main."""
    before, after = read_tags(file_at("HEAD", TAGS_FILE)), read_tags(Path(TAGS_FILE).read_text())
    return [service for service in after if after[service] != before.get(service)]


def close_leftovers() -> None:
    """Close a deploy pull request that an interrupted run left open. This run replaces it."""
    for pr in json.loads(run("gh", "pr", "list", "--head", BRANCH, "--state", "open", "--json", "url")):
        run("gh", "pr", "close", pr["url"], "--comment", "Replaced by a newer deploy.")


def push_branch(title: str) -> str:
    """Commit the file on top of the current main and push it. Return the commit."""
    bot = f"{os.environ['BOT_NAME']}[bot]"
    run("git", "switch", "--force-create", BRANCH)
    identity = ["-c", f"user.name={bot}", "-c", f"user.email={bot}@users.noreply.github.com"]
    run("git", *identity, "commit", "--message", title, "--", TAGS_FILE)
    run("git", "push", "--force", "origin", BRANCH)
    return run("git", "rev-parse", "HEAD")


def open_pr(title: str, built_commit: str) -> str:
    """Open the pull request and return its address."""
    body = (
        f"Opened by the deploy job in `ci.yml` for {built_commit}. It merges itself when the "
        "required checks are green, and ArgoCD then rolls it out.\n\n"
        "To undo a deploy, revert this pull request first and the code change second."
    )
    return run("gh", "pr", "create", "--base", "main", "--head", BRANCH, "--title", title, "--body", body)


def wait_for_merge(pr: str) -> bool:
    """True once GitHub has merged the pull request, False when the time is up."""
    deadline = time.monotonic() + WAIT_MINUTES * 60
    while time.monotonic() < deadline:
        state = json.loads(run("gh", "pr", "view", pr, "--json", "state"))["state"]
        if state != "OPEN":
            return state == "MERGED"
        time.sleep(POLL_SECONDS)
    return False


def main() -> int:
    services = changed_services()
    if not services:
        print("OK: nothing to deploy")
        return 0
    built_commit = os.environ["BUILT_COMMIT"]
    title = f"Deploy {' and '.join(services)} {built_commit[:7]}"

    close_leftovers()
    head = push_branch(title)
    pr = open_pr(title, built_commit)
    # DECISION: --match-head-commit merges exactly the commit pushed above. If anything else
    # reaches the branch in between, GitHub refuses.
    run("gh", "pr", "merge", pr, "--auto", "--merge", "--match-head-commit", head)
    print(f"{title}: {pr}", flush=True)

    if wait_for_merge(pr):
        print("OK: merged. ArgoCD picks it up within a few minutes")
        return 0
    # DECISION: close it instead of leaving it open. A forgotten pull request with auto-merge
    # switched on could deploy old code days later.
    run("gh", "pr", "close", pr, "--comment", f"Not merged within {WAIT_MINUTES} minutes, so the deploy gave up.")
    print(f"FAILED: not merged. The red check is on {pr}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
