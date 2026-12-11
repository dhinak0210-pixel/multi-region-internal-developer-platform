# Local Kubernetes Verification with Kind

AtlasIDP verifies Kubernetes workloads, Helm charts, Kustomize overlays, Kyverno policies, Argo CD synchronization, Argo Rollouts canary/rollback workflows, and live catalog integration locally at **\$0 cloud cost** using Kubernetes in Docker (`kind`).

> **Scope Boundary**: Passing checks on a single-node local Kind cluster prove manifest correctness, security contexts, admission rules, GitOps sync, and canary lifecycle mechanics. They **do not** verify AWS EKS control-plane IAM/IRSA, AWS ALB Ingress provisioning, Multi-AZ node scheduling, Aurora Global DB failover, Route 53 DNS failover, or AWS FIS experiments.

## 1. Repeatable Scripts

| Script | Purpose |
| :--- | :--- |
| [`scripts/kind-up.sh`](../../scripts/kind-up.sh) | Creates cluster `atlasidp-prod-readiness`, builds and imports single-architecture images directly into containerd, builds an in-cluster Git mirror (`atlasidp-git-server`), and installs Kyverno `v1.20.0`, `metrics-server v0.7.2`, Argo Rollouts `v1.11.0`, Argo CD `v3.6.6`, and Prometheus `v2.55.0`. |
| [`scripts/kind-deploy-test.sh`](../../scripts/kind-deploy-test.sh) | Executes 6 live cluster test stages (Helm, Kustomize server dry-run, Kyverno admission denials + compliant pod ready, Argo CD sync + HPA reconciliation, Argo Rollouts canary pause + broken-revision zero-downtime + rollback, and `/api/catalog` live backend probes). |
| [`scripts/kind-down.sh`](../../scripts/kind-down.sh) | Stops any lingering `kubectl` proxies and deletes the Kind cluster cleanly (`kind delete cluster --name atlasidp-prod-readiness`). |

## 2. Issues Uncovered & Fixed via Real Cluster Execution

Running against real controllers exposed four defects that YAML linting alone did not detect:
1. **Missing Workload ServiceAccount**: `gitops/rollouts/mlops-rollout.yaml` specified `serviceAccountName: mlops-inference-sa`, which was omitted from `gitops/clusters/mumbai/namespace.yaml` and `gitops/clusters/sydney/namespace.yaml`, preventing ReplicaSet pod creation (`serviceaccount "mlops-inference-sa" not found`). Fixed by defining `ServiceAccount/mlops-inference-sa` (`automountServiceAccountToken: false`) in both regional overlays.
2. **Kyverno Platform Namespace Exemption Gap**: `require-namespace-quota.yaml` exempted `argocd` and `monitoring`, whereas the four Pod `ValidatingPolicy` files (`require-non-root.yaml`, `require-security-context.yaml`, `require-resource-limits.yaml`, `restrict-image-registry-and-tag.yaml`) blocked Argo CD's `redis-secret-init` Job in `argocd`. Fixed by aligning all five policies to exempt `kube-system`, `kube-public`, `kube-node-lease`, `kyverno`, `argocd`, `monitoring`, `amazon-guardduty`, and `argo-rollouts` (never exempting workload namespaces).
3. **Argo CD vs HPA Replica Fight**: Installing `metrics-server` enabled `HorizontalPodAutoscaler/mlops-inference-api-hpa` (`cpu: 0%/70%`), scaling `mlops-inference-api` from `4` down to `2–3` replicas and triggering endless `OutOfSync`/`selfHeal` churn against `spec.replicas: 4` in Git. Fixed by adding `ignoreDifferences` (`/spec/replicas` on `argoproj.io/Rollout`) and `RespectIgnoreDifferences=true` in [`gitops/argocd/mlops-application.yaml`](../../gitops/argocd/mlops-application.yaml) and the Kind test app.
4. **Argo CD Controller `Ingress` Progressing State Without AWS ALB**: Without AWS Load Balancer Controller on Kind, `Ingress/mlops-inference-ingress` remains in `Progressing` indefinitely; `scripts/kind-up.sh` configures an `argocd-cm` local Lua health rule explicitly for Kind.

## 3. Observed Verification Output (Run Evidence)

```text
=== [1/6] Helm lint, template, and live deployment ===
1 chart(s) linted, 0 chart(s) failed
deployment "atlasidp-helm-mlops" successfully rolled out
atlasidp-helm-mlops-5b4f57b545-2kg7k runAsNonRoot=true readOnlyRoot=true cpuLimit=500m
HELM_HEALTH={"status":"healthy","service":"mlops-service","region":"ap-south-1"}
HELM_READY={"status":"ready"}

=== [2/6] Kustomize manifest validation ===
KUSTOMIZE_SERVER_DRY_RUN=PASSED

=== [3/6] Live Kyverno ValidatingPolicy admission enforcement ===
KYVERNO_NON_COMPLIANT_RC=1
Error from server (Forbidden): ... violates PodSecurity "restricted:latest" ...
KYVERNO_UNAPPROVED_REGISTRY_RC=1
Error from server: ... admission webhook "vpol.validate.kyverno.svc-fail" denied the request: Policy restrict-image-registry-and-tag failed ...
KYVERNO_BAD_QUOTA_RC=1 ... Policy require-namespace-quota failed ...
KYVERNO_COMPLIANT_POD_ADMITTED_AND_READY=PASSED (compliant-test-pod 1/1 Running)

=== [4/6] Live Argo CD Synchronization (gitops/clusters/mumbai) ===
atlasidp-mlops-kind   Synced   Healthy
rollout.argoproj.io/mlops-inference-api   4   4   4   4

=== [5/6] Live Argo Rollouts Canary Update + Failed-Canary Rollback Verification ===
rollout canary step #5: phase=Paused canaryWeight=20 (v1.4.3 canary + v1.4.2 stable)
mlops-inference-api-6d456f8d89-b6ln8   Pending   false   .../atlasidp/platform:v9.9.9-broken
STABLE_DURING_BROKEN_CANARY_HTTP={"status":"healthy","service":"mlops-inference-api","region":"ap-south-1"}
rollback recovery check #11: phase=Healthy readyReplicas=4 nonStablePods=0

=== [6/6] Live Developer Catalog Integration vs Real Kind Backends ===
LIVE_KIND_CATALOG_STATE: LIVE
  integration[argocd]: state=LIVE data={'application_count': 1} error=None
  integration[kubernetes]: state=LIVE data={'namespace': 'mlops-production', 'deployment_count': 0, 'pod_count': 4, 'ready_pods': 4, 'total_restarts': 0} error=None
  integration[argo_rollouts]: state=LIVE data={'rollout_count': 1} error=None
  integration[prometheus]: state=LIVE data={'request_rate_rps': 0.9322, 'error_rate_pct': 0.0, 'availability_pct': 100.0, 'p95_latency_ms': 4.75, 'slo_target_availability_pct': 99.9} error=None
KIND_DEPLOY_TEST_ALL_PASSED
```

## 4. Cleanup

```bash
./scripts/kind-down.sh
```
