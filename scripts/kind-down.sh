#!/usr/bin/env bash
# Tear down local AtlasIDP Kind cluster cleanly to reclaim host RAM and CPU.
set -euo pipefail

KIND_CLUSTER_NAME="${KIND_CLUSTER_NAME:-atlasidp-prod-readiness}"

if command -v pkill >/dev/null 2>&1; then
  pkill -f "kubectl --context kind-${KIND_CLUSTER_NAME}" >/dev/null 2>&1 || true
fi

if ! command -v kind >/dev/null 2>&1; then
  echo "ERROR: kind binary not found in PATH" >&2
  exit 1
fi

if kind get clusters 2>/dev/null | grep -qx "${KIND_CLUSTER_NAME}"; then
  echo "Deleting Kind cluster '${KIND_CLUSTER_NAME}'..."
  kind delete cluster --name "${KIND_CLUSTER_NAME}"
  echo "Kind cluster '${KIND_CLUSTER_NAME}' deleted."
else
  echo "Kind cluster '${KIND_CLUSTER_NAME}' does not exist; nothing to clean up."
fi
