# Level 3 · Aware
"""Which nodes may be deleted? And do the YAML files still grant exactly what the script needs?"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import cleanup
import pytest
import yaml

NOW = datetime(2027, 1, 2, 2, 0, tzinfo=UTC)
FOLDER = Path(__file__).parent


def node(name: str, role: str | None, status: str = "Unknown", minutes: int = 180) -> cleanup.Node:
    """A node whose Ready condition has had this status for so many minutes."""
    since = (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")  # the API's format
    return {
        "metadata": {"name": name, "labels": {"node-role": role} if role else {}, "creationTimestamp": since},
        "status": {"conditions": [{"type": "Ready", "status": status, "lastTransitionTime": since}]},
    }


CONTROL = node("control", "control", "True")
LIVE = node("new", "inference", "True")


def dead_names(*nodes: cleanup.Node) -> list[str]:
    return [dead["metadata"]["name"] for dead in cleanup.find_dead(list(nodes), NOW)]


def test_the_outage_of_january_2_is_cleaned_up():
    dead = [node(name, "inference") for name in ("ip-233", "ip-42", "ip-52")]
    assert dead_names(CONTROL, LIVE, *dead) == ["ip-233", "ip-42", "ip-52"]


@pytest.mark.parametrize("status", ["Unknown", "False"])
def test_both_kinds_of_not_ready_count(status: str):
    assert dead_names(LIVE, node("old", "inference", status)) == ["old"]


def test_a_short_absence_is_not_death():
    assert dead_names(LIVE, node("rebooting", "inference", minutes=29)) == []
    assert dead_names(LIVE, node("gone", "inference", minutes=30)) == ["gone"]


def test_without_a_working_replacement_inference_nodes_stay():
    assert dead_names(CONTROL, node("a", "inference"), node("b", "inference")) == []


def test_gpu_nodes_need_no_replacement():
    assert dead_names(CONTROL, node("gpu", "gpu")) == ["gpu"]


def test_control_and_unlabeled_nodes_are_never_touched():
    # With a second, healthy control node: the rule is the role, not the missing replacement.
    assert dead_names(CONTROL, LIVE, node("old-control", "control"), node("stranger", None)) == []


def test_a_node_that_never_reported_counts_from_its_creation():
    silent = node("silent", "gpu")
    silent["status"] = {}
    assert dead_names(silent) == ["silent"]


def read(name: str) -> list[dict]:
    return list(yaml.safe_load_all((FOLDER / name).read_text()))


def test_the_job_may_only_list_and_delete_nodes():
    roles = [manifest for manifest in read("rbac.yaml") if manifest["kind"].endswith("Role")]
    assert [role["rules"] for role in roles] == [
        [{"apiGroups": [""], "resources": ["nodes"], "verbs": ["list", "delete"]}]
    ]


def test_the_job_runs_this_script():
    [generator] = read("kustomization.yaml")[0]["configMapGenerator"]
    pod = read("cronjob.yaml")[0]["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    [volume], [container] = pod["volumes"], pod["containers"]
    [mount] = container["volumeMounts"]
    assert generator["files"] == ["cleanup.py"]
    assert volume["configMap"]["name"] == generator["name"]
    assert container["command"] == ["python", f"{mount['mountPath']}/cleanup.py"]
