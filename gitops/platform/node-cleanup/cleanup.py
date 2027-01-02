# Level 1 · Own it
"""Delete the cluster's entries for servers that no longer exist.

A replaced spot server leaves a NotReady node behind, and k3s never deletes it. Three of them
are enough to break failover: from three dead nodes on, if they are at least 55% of a small
cluster, Kubernetes stops moving pods off dead nodes. On January 2, 2027 the site lost its
boxes for hours that way.

Started every 10 minutes by cronjob.yaml. Standard library only, so a plain Python image will do.
"""

import json
import logging
import os
import ssl
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

log = logging.getLogger("node-cleanup")

Node = dict[str, Any]  # a node as the Kubernetes API returns it

ROLE_LABEL = "node-role"
# DECISION: only roles whose servers come and go by themselves. The control node is not listed,
# so nothing in this file can delete it.
ALWAYS_ON_ROLES = {"inference"}  # the Auto Scaling group always starts a replacement
ON_DEMAND_ROLES = {"gpu"}  # scales to zero after a training run, so no replacement comes

# DECISION: 30 minutes, although failover needs only 30 seconds. A deleted entry doesn't come
# back by itself: the server joins again only when k3s restarts on it. So a short network
# problem must never look like a dead server.
DEAD_AFTER = timedelta(minutes=30)

LOGIN_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")  # put there by Kubernetes
TIMEOUT_S = 10


class Cluster:
    """The two API calls this job may make (see rbac.yaml): list nodes and delete one."""

    def __init__(self, url: str, token: str, ca_file: Path) -> None:
        self.url, self.token = url, token
        self.tls = ssl.create_default_context(cafile=str(ca_file))

    @classmethod
    def from_pod(cls) -> "Cluster":
        """Log in with the service account that Kubernetes mounts into the pod."""
        address = f"{os.environ['KUBERNETES_SERVICE_HOST']}:{os.environ['KUBERNETES_SERVICE_PORT']}"
        return cls(f"https://{address}", (LOGIN_DIR / "token").read_text(), LOGIN_DIR / "ca.crt")

    def nodes(self) -> list[Node]:
        return self._call("GET", "/api/v1/nodes")["items"]

    def delete(self, node: Node) -> None:
        """Delete this node, but only if it is still exactly what we looked at.

        DECISION: the API server compares both values and answers 409 if the node has changed,
        for example because it came back in the last second.
        """
        seen = node["metadata"]
        conditions = {"uid": seen["uid"], "resourceVersion": seen["resourceVersion"]}
        self._call("DELETE", f"/api/v1/nodes/{seen['name']}", {"preconditions": conditions})

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        request = urllib.request.Request(
            self.url + path,
            method=method,
            data=json.dumps(body).encode() if body else None,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT_S, context=self.tls) as response:
            return json.load(response)


def find_dead(nodes: list[Node], now: datetime) -> list[Node]:
    """Pick the entries that are safe to delete."""
    ready_roles = {role_of(node) for node in nodes if is_ready(node)}
    dead = []
    for node in nodes:
        if is_ready(node) or not_ready_for(node, now) < DEAD_AFTER:
            continue
        role = role_of(node)
        # DECISION: an always-on server is dead only if its replacement works. If every
        # inference node looks dead, the network may be the problem, and then they must stay.
        replaced = role in ALWAYS_ON_ROLES and role in ready_roles
        if replaced or role in ON_DEMAND_ROLES:
            dead.append(node)
    return dead


def role_of(node: Node) -> str | None:
    return node["metadata"].get("labels", {}).get(ROLE_LABEL)


def ready_condition(node: Node) -> dict[str, str] | None:
    conditions = node.get("status", {}).get("conditions", [])
    return next((condition for condition in conditions if condition["type"] == "Ready"), None)


def is_ready(node: Node) -> bool:
    """Only "True" counts. A server that vanished shows "Unknown", not "False"."""
    condition = ready_condition(node)
    return condition is not None and condition["status"] == "True"


def not_ready_for(node: Node, now: datetime) -> timedelta:
    """Time since the node stopped being ready, or since it was created if it never was."""
    condition = ready_condition(node)
    since = condition["lastTransitionTime"] if condition else node["metadata"]["creationTimestamp"]
    return now - datetime.fromisoformat(since)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cluster = Cluster.from_pod()
    nodes = cluster.nodes()
    not_ready = [node for node in nodes if not is_ready(node)]
    deleted = failed = 0

    for node in find_dead(nodes, datetime.now(UTC)):
        name = node["metadata"]["name"]
        try:
            cluster.delete(node)
        except urllib.error.HTTPError as error:  # the others still deserve their turn
            failed += 1
            log.warning("could not delete node=%s: HTTP %d %s", name, error.code, error.reason)
        else:
            deleted += 1
            log.info("deleted node=%s role=%s", name, role_of(node))

    log.info("nodes=%d not_ready=%d deleted=%d failed=%d", len(nodes), len(not_ready), deleted, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
