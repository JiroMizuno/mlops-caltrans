# Level 1 · Own it
"""Render every service the way ArgoCD will, and fail if the result can't be right.

Run by pr-checks.yml on every pull request. Without it, nothing reads gitops/ before ArgoCD
does, and by then the change is already on main. It happened on January 1, 2027: a lost line
break dropped one file from the list, every check was green, and all services disappeared.
"""

import re
import subprocess
import sys
from pathlib import Path

import yaml

APPSET = Path("gitops/apps/serving.yaml")
FAKE_REGISTRY = "registry.example"  # the real address holds the AWS account ID
WORKLOADS = ("Deployment", "CronJob")


def read_appset() -> tuple[list[str], dict]:
    """Return the service names and the chart source from the ApplicationSet itself.

    DECISION: read the real file instead of repeating its list of value files here. A copy
    would still be right when the original is broken, which is exactly the case to catch.
    """
    spec = yaml.safe_load(APPSET.read_text())["spec"]
    generators = spec["generators"][0]["matrix"]["generators"]
    elements = next(generator["list"]["elements"] for generator in generators if "list" in generator)
    return [element["service"] for element in elements], spec["template"]["spec"]["source"]


def render(service: str, source: dict) -> list[dict]:
    """Run Helm with the same value files and parameters that ArgoCD would use."""
    command = ["helm", "template", service, source["path"]]
    for file in source["helm"]["valueFiles"]:
        command += ["--values", file.replace("{{ .service }}", service).lstrip("/")]
    for parameter in source["helm"]["parameters"]:
        command += ["--set", f"{parameter['name']}={FAKE_REGISTRY}"]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise ValueError(result.stderr.strip())
    return [manifest for manifest in yaml.safe_load_all(result.stdout) if manifest]


def image_of(workload: dict) -> str:
    """Return the image of the first container. A CronJob nests its pod one level deeper."""
    spec = workload["spec"]
    pod = spec["jobTemplate"]["spec"]["template"] if workload["kind"] == "CronJob" else spec["template"]
    return pod["spec"]["containers"][0]["image"]


def is_on_main(commit: str) -> bool:
    """True if this commit was merged. Needs the full history, see fetch-depth in pr-checks.yml."""
    command = ["git", "merge-base", "--is-ancestor", commit, "origin/main"]
    return subprocess.run(command, capture_output=True).returncode == 0


def find_problem(service: str, source: dict) -> str | None:
    """Return what is wrong with one service, or None."""
    try:
        workloads = [manifest for manifest in render(service, source) if manifest["kind"] in WORKLOADS]
    except ValueError as error:
        return f"Helm can't render it: {error}"
    if len(workloads) != 1:
        return f"expected one Deployment or CronJob, got {len(workloads)}. ArgoCD would delete what runs now"
    image = image_of(workloads[0])
    match = re.fullmatch(rf"{re.escape(FAKE_REGISTRY)}/traffic-mlops/{service}:sha-([0-9a-f]{{40}})", image)
    if not match:
        return f"unexpected image {image}"
    # DECISION: only code that was merged may run. With this rule, even someone who stole the
    # bot's key could only switch between images that main has already built.
    if not is_on_main(match[1]):
        return f"its tag {match[1][:7]} is not a commit on main"
    return None


def main() -> int:
    services, source = read_appset()
    problems = {service: problem for service in services if (problem := find_problem(service, source))}
    for service, problem in problems.items():
        print(f"FAILED: {service}: {problem}")
    if not services:
        print("FAILED: the ApplicationSet lists no services")
        return 1
    if not problems:
        print(f"OK: {', '.join(services)} each render to one workload with an image from main")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
