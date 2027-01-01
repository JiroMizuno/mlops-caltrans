# Level 2 · Fluent
"""Decide which services need a new image, and write their tags into image-tags.yaml.

ci.yml calls this twice. `plan` names the services whose code differs from what runs now, so
only those are built. `write` then puts the new tag of exactly those services into the file.
It needs the full Git history, but no login of any kind.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

TAGS_FILE = "gitops/serving/image-tags.yaml"
ALWAYS_COMPARED = (".dockerignore", "services/{service}/Dockerfile")

SERVICE_LINE = re.compile(r"^  ([a-z][a-z0-9-]*):\s*$")
TAG_LINE = re.compile(r"^(    tag: )(\S+)")
BUILT_TAG = re.compile(r"^sha-([0-9a-f]{40})$")


def git(*args: str) -> subprocess.CompletedProcess[str]:
    """Run git. The caller decides what an exit code means, because some are answers."""
    return subprocess.run(["git", *args], capture_output=True, text=True)


def file_at(ref: str, path: str) -> str:
    """Return a file as it is in one commit."""
    result = git("show", f"{ref}:{path}")
    if result.returncode != 0:
        raise SystemExit(f"FAILED: can't read {path} at {ref}: {result.stderr.strip()}")
    return result.stdout


def read_tags(text: str) -> dict[str, str]:
    """Return {service: tag} from the text of image-tags.yaml."""
    tags: dict[str, str] = {}
    service = ""
    for line in text.splitlines():
        if match := SERVICE_LINE.match(line):
            service = match[1]
        elif match := TAG_LINE.match(line):
            tags[service] = match[2]
    return tags


def replace_tags(text: str, new_tags: dict[str, str]) -> str:
    """Return the text with the given tags changed and every other character the same.

    DECISION: edit lines instead of loading and dumping YAML, which would drop the comments.
    """
    lines = text.splitlines(keepends=True)
    service = ""
    for number, line in enumerate(lines):
        if match := SERVICE_LINE.match(line):
            service = match[1]
        elif TAG_LINE.match(line) and service in new_tags:
            lines[number] = TAG_LINE.sub(rf"\g<1>{new_tags[service]}", line)
    return "".join(lines)


def copied_paths(dockerfile: str) -> list[str]:
    """Return the repo paths that a Dockerfile copies into the image."""
    paths: list[str] = []
    for line in dockerfile.replace("\\\n", " ").splitlines():
        words = line.split()
        if not words or words[0].upper() not in ("COPY", "ADD") or "--from=" in line:
            continue
        sources = [word for word in words[1:-1] if not word.startswith("--")]
        # A download is part of the Dockerfile itself, which is compared as well.
        paths += [source for source in sources if "://" not in source]
    return paths


def is_ancestor(older: str, newer: str) -> bool:
    """True if `newer` already contains `older`. A commit contains itself."""
    return git("merge-base", "--is-ancestor", older, newer).returncode == 0


def needs_new_image(service: str, deployed_tag: str, commit: str) -> bool:
    """True if the code of a service at `commit` differs from the code in the deployed image.

    DECISION: compare with what runs, not with the previous commit. A merge whose deploy
    failed or was skipped is then picked up by the next one.
    """
    tag = BUILT_TAG.match(deployed_tag)
    if not tag or git("cat-file", "-e", f"{tag[1]}^{{commit}}").returncode != 0:
        return True  # a new service, or a tag we can't compare with: building is the safe answer
    deployed = tag[1]
    if is_ancestor(commit, deployed):
        return False  # re-running an old workflow must never bring old code back
    paths = [path.format(service=service) for path in ALWAYS_COMPARED]
    paths += copied_paths(file_at(commit, f"services/{service}/Dockerfile"))
    return git("diff", "--quiet", deployed, commit, "--", *paths).returncode != 0


def plan(commit: str, tags_from: str) -> list[str]:
    """Return every service that needs a new image, in alphabetical order."""
    tags = read_tags(file_at(tags_from, TAGS_FILE))
    files = git("ls-tree", "-r", "--name-only", commit, "services/").stdout.splitlines()
    services = sorted(path.split("/")[1] for path in files if re.fullmatch(r"services/[^/]+/Dockerfile", path))
    return [service for service in services if needs_new_image(service, tags.get(service, ""), commit)]


def write(services: list[str], commit: str) -> list[str]:
    """Set the tags of these services in the checked-out file. Return the ones that changed."""
    path = Path(TAGS_FILE)
    text = path.read_text()
    tags = read_tags(text)
    # Checked again, because the file on main may be newer than the one `plan` looked at.
    changed = [s for s in services if s in tags and needs_new_image(s, tags[s], commit)]
    path.write_text(replace_tags(text, {service: f"sha-{commit}" for service in changed}))
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan_args = commands.add_parser("plan", help="print the services that need a new image, as JSON")
    plan_args.add_argument("--commit", required=True)
    plan_args.add_argument("--tags-from", required=True, help="commit or branch whose image-tags.yaml counts")
    write_args = commands.add_parser("write", help="set the tags in the checked-out file")
    write_args.add_argument("--commit", required=True, help="full SHA the images were built from")
    write_args.add_argument("--services", required=True, type=json.loads, help="the JSON that plan printed")
    args = parser.parse_args()

    if args.command == "plan":
        print(json.dumps(plan(args.commit, args.tags_from)))
    else:
        changed = write(args.services, args.commit)
        print("new tags for:", ", ".join(changed) or "nothing, main is already up to date")


if __name__ == "__main__":
    main()
