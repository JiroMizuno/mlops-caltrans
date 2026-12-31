#!/usr/bin/env bash
# Level 2 · Fluent
# Turns an empty k3s cluster into one that follows this repo. Run on the control node, once
# after every rebuild. Safe to repeat. Bash, not Python: it only calls aws and kubectl.
#
# It puts the two values in the cluster that may not be in Git: the registry address, which
# contains the AWS account ID, and the tunnel token.
set -euo pipefail

REGION="ap-northeast-1"
TUNNEL_TOKEN_PARAMETER="/traffic-mlops/cloudflared/tunnel-token"
GITOPS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# DECISION: server-side apply everywhere. ArgoCD's resource definitions are too large for
# the normal kind, and --force-conflicts takes fields back from ArgoCD on a repeat run.
apply() {
  k apply --server-side --force-conflicts "$@"
}

install_argocd() {
  k create namespace argocd --dry-run=client -o yaml | apply -f -
  apply -k "$GITOPS_DIR/platform/argocd"
  k -n argocd rollout status deployment --timeout=10m
  k -n argocd rollout status statefulset --timeout=10m
}

# The registry goes in an annotation on ArgoCD's record of this cluster. The name, server
# and config values are ArgoCD's own defaults for "the cluster I run in".
store_registry() {
  local account_id
  account_id="$(aws sts get-caller-identity --query Account --output text)"
  [[ "$account_id" =~ ^[0-9]{12}$ ]] || { echo "could not read the AWS account ID" >&2; return 1; }

  apply -f - <<YAML
apiVersion: v1
kind: Secret
metadata:
  name: in-cluster
  namespace: argocd
  labels:
    argocd.argoproj.io/secret-type: cluster
  annotations:
    traffic-mlops/ecr-registry: "${account_id}.dkr.ecr.${REGION}.amazonaws.com"
stringData:
  name: in-cluster
  server: https://kubernetes.default.svc
  config: '{"tlsClientConfig":{"insecure":false}}'
YAML
}

# DECISION: the token travels through a pipe, never as an argument, so it doesn't show up in
# the process list.
store_tunnel_token() {
  local token
  token="$(aws ssm get-parameter --region "$REGION" --name "$TUNNEL_TOKEN_PARAMETER" \
    --with-decryption --query Parameter.Value --output text)"

  apply -f "$GITOPS_DIR/platform/cloudflared/namespace.yaml"
  printf '%s' "$token" \
    | k -n cloudflared create secret generic tunnel-token --from-file=token=/dev/stdin --dry-run=client -o yaml \
    | apply -f -
}

main() {
  install_argocd
  store_registry
  store_tunnel_token
  apply -f "$GITOPS_DIR/bootstrap/root-app.yaml" # last: from here on, ArgoCD does the work
  echo "OK: ArgoCD is running and follows gitops/apps. Next: k -n argocd get applications"
}

main