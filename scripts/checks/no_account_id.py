# Level 1 · Own it
"""Fail if an AWS account ID or a full ECR address is in any tracked file.

Run by pr-checks.yml on every pull request, and by the git pre-commit hook on the laptop.
The hook is the one that prevents a leak: once a branch is pushed, it is already public.
"""

import re
import subprocess
import sys
from pathlib import Path

# DECISION: match the shape of the ID, not the real value. Comparing with the real one
# would need a secret, and pull requests from forks don't get secrets.
PATTERNS = {
    "ECR address": re.compile(r"[0-9]{12}\.dkr\.ecr\."),
    "12-digit number": re.compile(r"(?<![0-9A-Za-z])[0-9]{12}(?![0-9A-Za-z])"),
}
# AWS's own documentation examples, safe to use as dummies.
DUMMY_IDS = ("123456789012", "111122223333", "000000000000")


def tracked_files() -> list[Path]:
    """Files git knows about, staged ones included. Ignored files such as .tfvars are not."""
    names = subprocess.run(["git", "ls-files", "-z"], check=True, capture_output=True, text=True).stdout
    return [Path(name) for name in names.split("\0") if name]


def find_leaks(path: Path) -> list[str]:
    """Return one 'file:line: kind' entry per hit."""
    if not path.is_file():  # deleted in the working tree, or a submodule
        return []
    leaks = []
    for number, line in enumerate(path.read_text(errors="replace").splitlines(), start=1):
        for dummy in DUMMY_IDS:
            line = line.replace(dummy, "")
        kind = next((name for name, pattern in PATTERNS.items() if pattern.search(line)), None)
        if kind:
            # DECISION: never print the line itself. The log of a public repo is public,
            # so the check would leak what it found.
            leaks.append(f"{path}:{number}: {kind}")
    return leaks


def main() -> int:
    files = tracked_files()
    leaks = [leak for path in files for leak in find_leaks(path)]
    if leaks:
        print("FAILED: possible AWS account ID in", *leaks, sep="\n  ")
        return 1
    print(f"OK: no AWS account ID in {len(files)} tracked files")
    return 0


if __name__ == "__main__":
    sys.exit(main())