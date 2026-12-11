#!/usr/bin/env bash
# Provision a lightweight local Kind cluster with Kyverno, Argo Rollouts, Argo CD, and Prometheus.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
KIND_CLUSTER_NAME="${KIND_CLUSTER_NAME:-atlasidp-prod-readiness}"

# Ensure loopback and cluster service discovery bypass outbound corporate/sandbox proxies
export NO_PROXY="${NO_PROXY:+${NO_PROXY},}127.0.0.1,localhost,0.0.0.0,.local,.svc,.cluster.local"
export no_proxy="${NO_PROXY}"

for cmd in docker kind kubectl helm; do
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    echo "ERROR: Required CLI tool '${cmd}' not found in PATH" >&2
    exit 1
  fi
done

if ! kind get clusters 2>/dev/null | grep -qx "${KIND_CLUSTER_NAME}"; then
  echo "[1/6] Creating Kind cluster '${KIND_CLUSTER_NAME}'..."
  kind create cluster --name "${KIND_CLUSTER_NAME}" --wait 90s
else
  echo "[1/6] Using existing Kind cluster '${KIND_CLUSTER_NAME}'..."
  kind export kubeconfig --name "${KIND_CLUSTER_NAME}"
fi

echo "[2/6] Building and preloading MLOps + platform images into Kind..."
docker build -t mlops-service:0.1.0 "${REPO_ROOT}/applications/mlops-service" >/dev/null
docker tag mlops-service:0.1.0 replace-with-aws-account-id.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform:v1.4.2
docker tag mlops-service:0.1.0 replace-with-aws-account-id.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform:v1.4.3

# Load single-arch linux/amd64 image directly into Kind containerd (avoids multi-platform index digest errors)
import_into_kind() {
  local img="$1"
  if ! docker image inspect "${img}" >/dev/null 2>&1; then
    docker pull --platform linux/amd64 "${img}" >/dev/null
  fi
  if docker exec "${KIND_CLUSTER_NAME}-control-plane" ctr --namespace=k8s.io images ls -q 2>/dev/null | grep -Fxq "${img}"; then
    echo "  -> cached in Kind: ${img}"
    return 0
  fi
  echo "  -> importing ${img}"
  docker save "${img}" | docker exec -i "${KIND_CLUSTER_NAME}-control-plane" \
    ctr --namespace=k8s.io images import --platform linux/amd64 - >/dev/null
}

LOCAL_IMAGES=(
  "mlops-service:0.1.0"
  "replace-with-aws-account-id.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform:v1.4.2"
  "replace-with-aws-account-id.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform:v1.4.3"
)
for img in "${LOCAL_IMAGES[@]}"; do
  import_into_kind "${img}"
done

PLATFORM_IMAGES=(
  "reg.kyverno.io/kyverno/kyverno:v1.20.0"
  "reg.kyverno.io/kyverno/kyvernopre:v1.20.0"
  "quay.io/argoproj/argo-rollouts:v1.11.0"
  "ecr-public.aws.com/docker/library/redis:8.6.4-alpine"
  "quay.io/argoproj/argocd:v3.6.6"
  "registry.k8s.io/metrics-server/metrics-server:v0.7.2"
  "prom/prometheus:v2.55.0"
)
for img in "${PLATFORM_IMAGES[@]}"; do
  import_into_kind "${img}"
done

echo "[2b/6] Building and loading local Git mirror image for offline Argo CD sync..."
GIT_MIRROR_CTX="$(mktemp -d)"
trap 'rm -rf "${GIT_MIRROR_CTX}"' EXIT
mkdir -p "${GIT_MIRROR_CTX}/src"
cp -R "${REPO_ROOT}/gitops" "${REPO_ROOT}/applications" "${REPO_ROOT}/security" "${GIT_MIRROR_CTX}/src/"
git -C "${GIT_MIRROR_CTX}/src" init -b main >/dev/null
git -C "${GIT_MIRROR_CTX}/src" add . >/dev/null
git -C "${GIT_MIRROR_CTX}/src" -c user.name=AtlasIDP -c user.email=ci@atlasidp.internal commit -m "snapshot: gitops for kind" >/dev/null
git clone --bare "${GIT_MIRROR_CTX}/src" "${GIT_MIRROR_CTX}/atlasidp.git" >/dev/null 2>&1
cat > "${GIT_MIRROR_CTX}/Dockerfile" <<'EOF'
FROM alpine:3.20
RUN apk add --no-cache git git-daemon
COPY atlasidp.git /srv/git/atlasidp.git
RUN git -C /srv/git/atlasidp.git update-server-info
EXPOSE 9418
CMD ["git", "daemon", "--reuseaddr", "--base-path=/srv/git", "--export-all", "--verbose", "/srv/git"]
EOF
docker build -t atlasidp-git-mirror:local "${GIT_MIRROR_CTX}" >/dev/null
echo "  -> importing atlasidp-git-mirror:local"
docker save "atlasidp-git-mirror:local" | docker exec -i "${KIND_CLUSTER_NAME}-control-plane" \
  ctr --namespace=k8s.io images import --platform linux/amd64 - >/dev/null

echo "[3/6] Installing Kyverno Admission Controller..."
kubectl delete validatingpolicy --all --ignore-not-found=true >/dev/null 2>&1 || true
kubectl delete namespace kyverno --ignore-not-found=true --wait=true >/dev/null 2>&1 || true
helm repo add kyverno https://kyverno.github.io/kyverno/ >/dev/null 2>&1 || true
helm repo update kyverno >/dev/null
helm upgrade --install kyverno kyverno/kyverno \
  --namespace kyverno \
  --create-namespace \
  --no-hooks \
  --set admissionController.replicas=1 \
  --set backgroundController.enabled=false \
  --set cleanupController.enabled=false \
  --set reportsController.enabled=false \
  --wait \
  --timeout 180s

echo "[4/6] Installing Argo Rollouts controller..."
kubectl create namespace argo-rollouts --dry-run=client -o yaml | kubectl apply -f -
kubectl apply --server-side --force-conflicts -n argo-rollouts -f https://github.com/argoproj/argo-rollouts/releases/latest/download/install.yaml
kubectl -n argo-rollouts patch deployment argo-rollouts --type=json \
  -p='[{"op":"replace","path":"/spec/template/spec/containers/0/imagePullPolicy","value":"IfNotPresent"}]'
kubectl -n argo-rollouts delete pod -l app.kubernetes.io/name=argo-rollouts --ignore-not-found=true >/dev/null 2>&1 || true
kubectl -n argo-rollouts rollout status deployment/argo-rollouts --timeout=120s

echo "[5/6] Installing Argo CD + in-cluster Git repository mirror..."
helm uninstall argocd -n argocd >/dev/null 2>&1 || true
kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
helm upgrade --install argocd oci://ghcr.io/argoproj/argo-helm/argo-cd \
  --namespace argocd \
  --set global.image.imagePullPolicy=IfNotPresent \
  --set redis.image.pullPolicy=IfNotPresent \
  --set dex.enabled=false \
  --set notifications.enabled=false \
  --set applicationSet.enabled=false \
  --set 'configs.params.server\.insecure=true' \
  --wait \
  --timeout 240s

# Vanilla Kind has no AWS ALB Ingress Controller; prevent Ingress from holding Argo CD in permanent Progressing
kubectl -n argocd patch configmap argocd-cm --type merge -p '{
  "data": {
    "resource.customizations.health.networking.k8s.io_Ingress": "hs = {}\nhs.status = \"Healthy\"\nhs.message = \"Local Kind mode (AWS ALB controller not present)\"\nreturn hs\n"
  }
}'
kubectl -n argocd rollout restart statefulset/argocd-application-controller >/dev/null 2>&1 || true
kubectl -n argocd rollout status statefulset/argocd-application-controller --timeout=90s

cat <<'YAML' | kubectl apply -n argocd -f -
apiVersion: apps/v1
kind: Deployment
metadata:
  name: atlasidp-git-server
  labels:
    app: atlasidp-git-server
spec:
  replicas: 1
  selector:
    matchLabels:
      app: atlasidp-git-server
  template:
    metadata:
      labels:
        app: atlasidp-git-server
    spec:
      containers:
        - name: git-daemon
          image: atlasidp-git-mirror:local
          imagePullPolicy: IfNotPresent
          ports:
            - name: git
              containerPort: 9418
          resources:
            requests:
              cpu: 20m
              memory: 32Mi
            limits:
              cpu: 100m
              memory: 96Mi
---
apiVersion: v1
kind: Service
metadata:
  name: atlasidp-git-server
spec:
  selector:
    app: atlasidp-git-server
  ports:
    - name: git
      port: 9418
      targetPort: 9418
YAML
kubectl -n argocd rollout restart deployment/atlasidp-git-server
kubectl -n argocd rollout status deployment/atlasidp-git-server --timeout=60s

echo "[6/6] Deploying Prometheus (prometheus-operated.monitoring.svc.cluster.local:9090)..."
kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace monitoring kubernetes.io/metadata.name=monitoring --overwrite >/dev/null
cat <<'YAML' | kubectl apply -n monitoring -f -
apiVersion: v1
kind: ConfigMap
metadata:
  name: prometheus-config
data:
  prometheus.yml: |
    global:
      scrape_interval: 5s
      evaluation_interval: 5s
    scrape_configs:
      - job_name: prometheus
        static_configs:
          - targets: ["127.0.0.1:9090"]
      - job_name: mlops-canary
        metrics_path: /metrics
        static_configs:
          - targets: ["mlops-inference-api-canary.mlops-production.svc.cluster.local:80"]
            labels:
              service: mlops-inference-api-canary
              namespace: mlops-production
      - job_name: mlops-stable
        metrics_path: /metrics
        static_configs:
          - targets: ["mlops-inference-api-stable.mlops-production.svc.cluster.local:80"]
            labels:
              service: mlops-inference-api-stable
              namespace: mlops-production
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: prometheus-operated
  labels:
    app: prometheus-operated
spec:
  replicas: 1
  selector:
    matchLabels:
      app: prometheus-operated
  template:
    metadata:
      labels:
        app: prometheus-operated
    spec:
      containers:
        - name: prometheus
          image: prom/prometheus:v2.55.0
          imagePullPolicy: IfNotPresent
          args:
            - --config.file=/etc/prometheus/prometheus.yml
            - --storage.tsdb.path=/prometheus
          ports:
            - name: web
              containerPort: 9090
          volumeMounts:
            - name: config
              mountPath: /etc/prometheus
            - name: data
              mountPath: /prometheus
          resources:
            requests:
              cpu: 50m
              memory: 64Mi
            limits:
              cpu: 250m
              memory: 256Mi
      volumes:
        - name: config
          configMap:
            name: prometheus-config
        - name: data
          emptyDir: {}
---
apiVersion: v1
kind: Service
metadata:
  name: prometheus-operated
spec:
  selector:
    app: prometheus-operated
  ports:
    - name: web
      port: 9090
      targetPort: 9090
YAML
kubectl -n monitoring rollout status deployment/prometheus-operated --timeout=90s

echo "[6b/6] Installing Kubernetes metrics-server for HPA and resource metrics..."
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.7.2/components.yaml
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p='[{"op":"replace","path":"/spec/template/spec/containers/0/imagePullPolicy","value":"IfNotPresent"}]' >/dev/null 2>&1 || true
if ! kubectl -n kube-system get deployment metrics-server -o jsonpath='{.spec.template.spec.containers[0].args}' | grep -q -- '--kubelet-insecure-tls'; then
  kubectl -n kube-system patch deployment metrics-server --type=json \
    -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
fi
kubectl -n kube-system rollout status deployment/metrics-server --timeout=120s

echo "KIND_UP_COMPLETE cluster=${KIND_CLUSTER_NAME}"
kubectl get pods -A
