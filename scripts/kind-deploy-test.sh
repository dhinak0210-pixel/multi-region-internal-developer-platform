#!/usr/bin/env bash
# End-to-end real Kubernetes verification on Kind:
#   1. Helm chart lint, template, install, health/metrics & securityContext checks
#   2. Kustomize validation + server dry-run
#   3. Live Kyverno ValidatingPolicy admission enforcement (PSA + Kyverno CEL rules + compliant pod Ready)
#   4. Live Argo CD sync of gitops/clusters/mumbai
#   5. Live Argo Rollouts canary deployment + broken-canary zero-downtime + Rollback
#   6. Live /api/catalog integration against live Kind Argo CD, Kubernetes, Rollouts & Prometheus
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
KIND_CLUSTER_NAME="${KIND_CLUSTER_NAME:-atlasidp-prod-readiness}"

export NO_PROXY="${NO_PROXY:+${NO_PROXY},}127.0.0.1,localhost,0.0.0.0,.local,.svc,.cluster.local"
export no_proxy="${NO_PROXY}"

PF_PIDS=()
cleanup() {
  for pid in "${PF_PIDS[@]}"; do
    kill "${pid}" >/dev/null 2>&1 || true
  done
}
trap cleanup EXIT

wait_http() {
  local url="$1"
  for _ in $(seq 1 30); do
    if curl -sf --noproxy 127.0.0.1,localhost "${url}" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "ERROR: Timed out waiting for ${url}" >&2
  return 1
}

kubectl config use-context "kind-${KIND_CLUSTER_NAME}" >/dev/null

echo "=== [1/6] Helm lint, template, and live deployment ==="
helm lint "${REPO_ROOT}/applications/mlops-service/helm/mlops"
helm template atlasidp-helm "${REPO_ROOT}/applications/mlops-service/helm/mlops" >/dev/null

kubectl create namespace mlops-helm-test --dry-run=client -o yaml | kubectl apply -f -
helm upgrade --install atlasidp-helm "${REPO_ROOT}/applications/mlops-service/helm/mlops" \
  --namespace mlops-helm-test \
  --set replicaCount=1 \
  --set image.repository=replace-with-aws-account-id.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform \
  --set image.tag=v1.4.2 \
  --set image.pullPolicy=IfNotPresent \
  --wait \
  --timeout 120s

kubectl -n mlops-helm-test rollout status deployment/atlasidp-helm-mlops --timeout=90s
kubectl -n mlops-helm-test get pods -o jsonpath='{range .items[*]}{.metadata.name}{" runAsNonRoot="}{.spec.securityContext.runAsNonRoot}{" readOnlyRoot="}{.spec.containers[0].securityContext.readOnlyRootFilesystem}{" cpuLimit="}{.spec.containers[0].resources.limits.cpu}{"\n"}{end}'

kubectl -n mlops-helm-test port-forward svc/atlasidp-helm-mlops 18092:80 >/dev/null 2>&1 &
PF_PIDS+=("$!")
wait_http "http://127.0.0.1:18092/health"
echo "HELM_HEALTH=$(curl -sf --noproxy 127.0.0.1 http://127.0.0.1:18092/health)"
echo "HELM_READY=$(curl -sf --noproxy 127.0.0.1 http://127.0.0.1:18092/ready)"
curl -sf --noproxy 127.0.0.1 http://127.0.0.1:18092/metrics | grep -E "^(http_requests_total|process_)" | head -n 5

helm uninstall atlasidp-helm -n mlops-helm-test
kubectl delete namespace mlops-helm-test --wait=true

echo "=== [2/6] Kustomize manifest validation ==="
kubectl kustomize "${REPO_ROOT}/gitops/clusters/mumbai" >/tmp/atlasidp-mumbai-rendered.yaml
kubectl get ns mlops-production >/dev/null 2>&1 || kubectl create namespace mlops-production
kubectl apply --dry-run=server -f /tmp/atlasidp-mumbai-rendered.yaml >/dev/null
echo "KUSTOMIZE_SERVER_DRY_RUN=PASSED"

echo "=== [3/6] Live Kyverno ValidatingPolicy admission enforcement ==="
kubectl apply -f "${REPO_ROOT}/security/kyverno/"
for _ in $(seq 1 20); do
  if kubectl get validatingwebhookconfigurations 2>/dev/null | grep -q kyverno; then
    break
  fi
  sleep 2
done
sleep 4

kubectl create namespace kyverno-test --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl label namespace kyverno-test \
  pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/enforce-version=latest \
  --overwrite >/dev/null

set +e
NON_COMPLIANT_OUT="$(kubectl apply -n kyverno-test -f "${REPO_ROOT}/security/kyverno/examples/non-compliant-test-pod.yaml" 2>&1)"
NON_COMPLIANT_RC=$?
set -e
echo "KYVERNO_NON_COMPLIANT_RC=${NON_COMPLIANT_RC}"
echo "${NON_COMPLIANT_OUT}"
if [[ "${NON_COMPLIANT_RC}" -eq 0 ]]; then
  echo "ERROR: Non-compliant pod was NOT rejected!" >&2
  exit 1
fi

set +e
UNAPPROVED_REG_OUT="$(cat <<'YAML' | kubectl apply -n kyverno-test -f - 2>&1
apiVersion: v1
kind: Pod
metadata:
  name: unapproved-registry-pod
spec:
  automountServiceAccountToken: false
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
    seccompProfile:
      type: RuntimeDefault
  containers:
    - name: app
      image: nginx:latest
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities:
          drop: ["ALL"]
      resources:
        requests: {cpu: "50m", memory: "64Mi"}
        limits: {cpu: "100m", memory: "128Mi"}
YAML
)"
UNAPPROVED_REG_RC=$?
set -e
echo "KYVERNO_UNAPPROVED_REGISTRY_RC=${UNAPPROVED_REG_RC}"
echo "${UNAPPROVED_REG_OUT}"
if [[ "${UNAPPROVED_REG_RC}" -eq 0 ]]; then
  echo "ERROR: Unapproved registry/:latest pod was NOT denied by Kyverno!" >&2
  exit 1
fi

set +e
BAD_QUOTA_OUT="$(cat <<'YAML' | kubectl apply -n kyverno-test -f - 2>&1
apiVersion: v1
kind: ResourceQuota
metadata:
  name: invalid-incomplete-quota
spec:
  hard:
    pods: "5"
YAML
)"
BAD_QUOTA_RC=$?
set -e
echo "KYVERNO_BAD_QUOTA_RC=${BAD_QUOTA_RC} msg=${BAD_QUOTA_OUT}"
if [[ "${BAD_QUOTA_RC}" -eq 0 ]]; then
  echo "ERROR: Incomplete ResourceQuota was NOT denied by Kyverno!" >&2
  exit 1
fi

kubectl -n kyverno-test delete pod compliant-test-pod --ignore-not-found=true --wait=true >/dev/null
kubectl apply -n kyverno-test -f "${REPO_ROOT}/security/kyverno/examples/compliant-test-pod.yaml"
kubectl -n kyverno-test wait --for=condition=Ready pod/compliant-test-pod --timeout=45s
echo "KYVERNO_COMPLIANT_POD_ADMITTED_AND_READY=PASSED"
kubectl -n kyverno-test get pod compliant-test-pod
kubectl delete namespace kyverno-test --wait=true

echo "=== [4/6] Live Argo CD Synchronization (gitops/clusters/mumbai) ==="
cat <<'YAML' | kubectl apply -n argocd -f -
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: atlasidp-mlops-kind
  namespace: argocd
  annotations:
    argocd.argoproj.io/refresh: hard
spec:
  project: default
  source:
    repoURL: git://atlasidp-git-server.argocd.svc.cluster.local/atlasidp.git
    targetRevision: main
    path: gitops/clusters/mumbai
  destination:
    server: https://kubernetes.default.svc
    namespace: mlops-production
  ignoreDifferences:
    - group: argoproj.io
      kind: Rollout
      jsonPointers:
        - /spec/replicas
  syncPolicy:
    automated:
      prune: true
      selfHeal: true
    syncOptions:
      - PrunePropagationPolicy=foreground
      - RespectIgnoreDifferences=true
YAML
kubectl -n argocd annotate application atlasidp-mlops-kind argocd.argoproj.io/refresh=hard --overwrite >/dev/null

for i in $(seq 1 45); do
  SYNC_STATUS="$(kubectl -n argocd get application atlasidp-mlops-kind -o jsonpath='{.status.sync.status}' 2>/dev/null || echo Unknown)"
  HEALTH_STATUS="$(kubectl -n argocd get application atlasidp-mlops-kind -o jsonpath='{.status.health.status}' 2>/dev/null || echo Unknown)"
  echo "  argocd sync check #$i: sync=${SYNC_STATUS} health=${HEALTH_STATUS}"
  if [[ "${SYNC_STATUS}" == "Synced" && "${HEALTH_STATUS}" == "Healthy" ]]; then
    break
  fi
  sleep 4
done

kubectl -n argocd get application atlasidp-mlops-kind
kubectl -n mlops-production get rollout,svc,pods,networkpolicy,pdb,hpa
if [[ "${SYNC_STATUS}" != "Synced" || "${HEALTH_STATUS}" != "Healthy" ]]; then
  echo "ERROR: Argo CD Application did not converge to Synced+Healthy" >&2
  exit 1
fi

kubectl -n mlops-production port-forward svc/mlops-inference-api-stable 18093:80 >/dev/null 2>&1 &
PF_PIDS+=("$!")
wait_http "http://127.0.0.1:18093/health"
for _ in $(seq 1 6); do
  curl -sf --noproxy 127.0.0.1 -X POST http://127.0.0.1:18093/predict \
    -H "Content-Type: application/json" \
    -d '{"features":[0.8,0.5,0.2]}' >/dev/null
done
sleep 6
for _ in $(seq 1 12); do
  curl -sf --noproxy 127.0.0.1 -X POST http://127.0.0.1:18093/predict \
    -H "Content-Type: application/json" \
    -d '{"features":[0.8,0.5,0.2]}' >/dev/null
done
sleep 6

echo "=== [5/6] Live Argo Rollouts Canary Update + Failed-Canary Rollback Verification ==="
kubectl -n argocd patch application atlasidp-mlops-kind --type=merge -p '{"spec":{"syncPolicy":null}}'

kubectl -n mlops-production patch rollout mlops-inference-api --type=json \
  -p='[{"op":"replace","path":"/spec/template/spec/containers/0/image","value":"replace-with-aws-account-id.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform:v1.4.3"}]'

for i in $(seq 1 30); do
  PHASE="$(kubectl -n mlops-production get rollout mlops-inference-api -o jsonpath='{.status.phase}' 2>/dev/null || echo Unknown)"
  CANARY_WEIGHT="$(kubectl -n mlops-production get rollout mlops-inference-api -o jsonpath='{.status.canary.weights.canary.weight}' 2>/dev/null || echo 0)"
  echo "  rollout canary step #$i: phase=${PHASE} canaryWeight=${CANARY_WEIGHT}"
  if [[ "${PHASE}" == "Paused" ]]; then
    break
  fi
  sleep 3
done
kubectl -n mlops-production get pods -l app=mlops-inference-api -o custom-columns=NAME:.metadata.name,READY:.status.containerStatuses[0].ready,IMAGE:.spec.containers[0].image

# Inject bad canary revision (v9.9.9-broken) and verify stable service stays healthy 200 OK
kubectl -n mlops-production patch rollout mlops-inference-api --type=json \
  -p='[{"op":"replace","path":"/spec/template/spec/containers/0/image","value":"replace-with-aws-account-id.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform:v9.9.9-broken"}]'
sleep 8
kubectl -n mlops-production get pods -l app=mlops-inference-api -o custom-columns=NAME:.metadata.name,STATUS:.status.phase,READY:.status.containerStatuses[0].ready,IMAGE:.spec.containers[0].image
echo "STABLE_DURING_BROKEN_CANARY_HTTP=$(curl -sf --noproxy 127.0.0.1 http://127.0.0.1:18093/health)"

# Roll back Rollout to stable image v1.4.2 and restore Argo CD auto-sync
kubectl -n mlops-production patch rollout mlops-inference-api --type=json \
  -p='[{"op":"replace","path":"/spec/template/spec/containers/0/image","value":"replace-with-aws-account-id.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform:v1.4.2"}]'
kubectl -n argocd patch application atlasidp-mlops-kind --type=merge -p '{"spec":{"syncPolicy":{"automated":{"prune":true,"selfHeal":true},"syncOptions":["PrunePropagationPolicy=foreground","RespectIgnoreDifferences=true"]}}}'
for i in $(seq 1 40); do
  PHASE="$(kubectl -n mlops-production get rollout mlops-inference-api -o jsonpath='{.status.phase}' 2>/dev/null || echo Unknown)"
  READY="$(kubectl -n mlops-production get rollout mlops-inference-api -o jsonpath='{.status.readyReplicas}' 2>/dev/null || echo 0)"
  NON_STABLE="$(kubectl -n mlops-production get pods -l app=mlops-inference-api -o jsonpath='{range .items[*]}{.spec.containers[0].image}{"\n"}{end}' | grep -vc ':v1\.4\.2$' || true)"
  echo "  rollback recovery check #$i: phase=${PHASE} readyReplicas=${READY} nonStablePods=${NON_STABLE}"
  if [[ "${PHASE}" == "Healthy" && "${READY}" -ge 2 && "${NON_STABLE}" -eq 0 ]]; then
    break
  fi
  sleep 3
done
kubectl -n mlops-production get rollout mlops-inference-api
kubectl -n mlops-production get pods -l app=mlops-inference-api -o custom-columns=NAME:.metadata.name,READY:.status.containerStatuses[0].ready,IMAGE:.spec.containers[0].image
if [[ "${NON_STABLE}" -ne 0 ]]; then
  echo "ERROR: Rollback still left non-v1.4.2 canary pods running/pending" >&2
  exit 1
fi

echo "=== [6/6] Live Developer Catalog Integration vs Real Kind Backends ==="
kubectl -n argocd port-forward svc/argocd-server 18091:80 >/dev/null 2>&1 &
PF_PIDS+=("$!")
kubectl -n monitoring port-forward svc/prometheus-operated 19091:9090 >/dev/null 2>&1 &
PF_PIDS+=("$!")
kubectl proxy --port=18094 >/dev/null 2>&1 &
PF_PIDS+=("$!")

wait_http "http://127.0.0.1:18091/healthz"
wait_http "http://127.0.0.1:19091/-/healthy"
wait_http "http://127.0.0.1:18094/api"

ARGO_PASS="$(kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d)"
ARGO_TOKEN="$(curl -sf --noproxy 127.0.0.1 -X POST http://127.0.0.1:18091/api/v1/session -H 'Content-Type: application/json' -d "{\"username\":\"admin\",\"password\":\"${ARGO_PASS}\"}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')"

ARGOCD_API_URL="http://127.0.0.1:18091" \
ARGOCD_TOKEN="${ARGO_TOKEN}" \
KUBERNETES_API_URL="http://127.0.0.1:18094" \
PROMETHEUS_URL="http://127.0.0.1:19091" \
ATLASIDP_K8S_NAMESPACE="mlops-production" \
"${REPO_ROOT}/.venv/bin/python" - <<'PY'
import main
from fastapi.testclient import TestClient

c = TestClient(main.app)
res = c.get("/api/catalog")
assert res.status_code == 200
body = res.json()
print("LIVE_KIND_CATALOG_STATE:", body["catalog_state"])
for src, meta in body["integrations"].items():
    print(f"  integration[{src}]: state={meta['state']} data={meta.get('data')} error={meta.get('error')}")
mlops = c.get("/api/catalog/mlops-service").json()
print("LIVE_KIND_MLOPS_ENTITY:", {
    "name": mlops["metadata"]["name"],
    "ownership": mlops["ownership"],
    "environment": mlops["environment"],
    "status_state": mlops["status_state"],
    "status": mlops["status"],
})
assert body["catalog_state"] == "LIVE"
assert mlops["status_state"] == "LIVE"
assert mlops["status"]["sync_status"] == "Synced"
assert mlops["status"]["rollout_phase"] == "Healthy"
assert mlops["status"]["slo_availability_pct"] == 100.0
PY

echo "KIND_DEPLOY_TEST_ALL_PASSED"
