# AtlasIDP Disaster Recovery (DR) Test & Verification Report

> **Report Date**: `2026-12-09`  
> **Prepared By**: SRE (`Agent 8`), FinOps (`Agent 9`), and QA & Release (`Agent 10`)  
> **Canonical Multi-Region Topology**: Active Primary `ap-south-1` (Mumbai) → Warm Standby DR `ap-southeast-2` (Sydney), with AWS global control-plane services in `us-east-1`  
> **Verification Posture**: **Local & Simulated DR Gates Verified (`5/5` Scenarios)** | **Live AWS Multi-Region & FIS Drills Pending Explicit AWS Approval, Active `aws login` Session, and Isolated Non-Production (`Staging`) Provisioning**

---

## 1. Executive Summary & Verification Boundary

This report documents AtlasIDP's end-to-end disaster recovery readiness across all **five failure domains** defined in `docs/runbooks/`:

1. **Kubernetes Cluster & Node Failure** (`docs/runbooks/eks-failure.md`, `docs/dr-reports/fis-experiments.json`)
2. **Application Deployment Failure** (`docs/runbooks/application-failure.md`, `gitops/rollouts/`)
3. **Database Failure** (`docs/runbooks/database-failure.md`, `infrastructure/modules/database/`)
4. **Primary Region Outage (`ap-south-1` → `ap-southeast-2`)** (`docs/runbooks/region-failure.md`, `docs/dr-reports/dr-failover.sh`)
5. **Security Incident & Policy Breach** (`docs/runbooks/security-incident.md`, `security/kyverno/`, `security/scp/`)

### Strict Separation: Local/Simulated Verification vs. Live AWS Drills

Under AtlasIDP's **Zero-Cost Policy** (`PROJECT_ROADMAP.md`, `PROJECT_STATUS.md`), **zero paid AWS resources have been provisioned** (`aws sts get-caller-identity` confirms no active AWS credentials: `Unable to locate credentials`). Accordingly, this report strictly separates:

- **Local / Simulated Verification (Executed & Directly Measured on `2026-12-09`)**:
  - Live Kubernetes pod self-healing & Kyverno `ValidatingPolicy` admission enforcement on `kind-atlasidp-local` (`Kubernetes v1.31.2`, `Kyverno v1.20.0`).
  - Live Argo Rollouts automated canary abort & rollback (`mlops-canary-demo/mlops-canary`) and Prometheus multi-window SLO burn-rate alerting (`atlasidp-prometheus` `v2.55.0` / `atlasidp-grafana` `11.4.0`).
  - Local PostgreSQL 16 (`atlasidp-postgres`) and Redis 7 (`atlasidp-redis`) health/persistence baseline and full syntax/dry-run validation of `docs/dr-reports/dr-failover.sh` (`--mode failover`, `switchover`, and `promote-replica`).
  - Shift-left static security gates (`checkov 3.4.14`, `trivy 0.77.0`) and SCP JSON validation (`security/scp/*.json`).
- **Live AWS Multi-Region & Chaos Drills (Pending Approval & AWS Auth)**:
  - Live Route 53 `3 x 30s` ALB blackhole failover (`FIS-02`), live `aws rds failover-global-cluster` / `remove-from-global-cluster` promotion, live `atlasidp-sydney-eks` scaling, S3/ECR CRR live pulls, and destructive AWS Fault Injection Service (`FIS`) node termination (`FIS-01`, `FIS-03`, `FIS-04`).
  - Live AWS drills **must** execute in an isolated non-production environment (`Staging` / sandbox account) with CloudWatch stop-condition alarms (`atlasidp-mlops-slo-critical`) active and explicit user cost approval (`FINOPS_REPORT.md`).

### Canonical Topology & Legacy Baseline Reconciliation

Earlier template artifacts (`docs/dr-reports/dr-drill-report.md`, `docs/adr/002-active-passive-multi-region.md`, and baseline runbooks in `docs/runbooks/*.md`) reference `us-east-1` / `us-west-2` and `idp.atlas.internal`. The active Terraform (`infrastructure/environments/{production,mumbai,sydney}`), GitOps overlays (`gitops/clusters/{mumbai,sydney}`), SCPs (`security/scp/deny-unauthorized-regions.json`), FIS template (`docs/dr-reports/fis-experiments.json`), and failover automation (`docs/dr-reports/dr-failover.sh`) implement **`ap-south-1` (Mumbai Active)** → **`ap-southeast-2` (Sydney Warm Standby)** with **`idp.atlasidp.internal`** (`us-east-1` reserved for AWS global control-plane APIs).

---

## 2. RTO / RPO Targets & Measured Results Matrix

AtlasIDP evaluates recovery against a three-tier objective hierarchy defined across `ARCHITECTURE.md`, `docs/architecture/architecture.md`, `docs/dr-reports/dr-drill-report.md`, and `docs/dr-reports/dr-failover.sh`:

- **Platform SLA Maximum Ceiling**: **RTO `< 60 min`** (`3600s`) | **RPO `< 15 min`** (`900s`)
- **Platform Internal SLO**: **RTO `< 30 min`** (`1800s`) | **RPO `< 5 min`** (`300s` / `300,000 ms`)
- **DR Drill Stretch Target**: **RTO `< 15 min`** (`900s`) | **RPO `< 1 min`** (`60s` / `60,000 ms`)

### Formal Measurement Formulas

$$\text{RTO}_{\text{actual}} = T_{\text{service\_restored\_dr}} - T_{\text{outage\_detected\_primary}}$$

$$\text{RPO}_{\text{actual}} = T_{\text{last\_committed\_tx\_primary}} - T_{\text{latest\_replicated\_tx\_dr}}$$

### Summary Scorecard Across All 5 DR Scenarios

| # | DR Scenario | Verification Type & Evidence | Measured / Simulated Recovery | Ceiling (`< 60m` RTO / `< 15m` RPO) | Internal SLO (`< 30m` RTO / `< 5m` RPO) | Drill Target (`< 15m` RTO / `< 1m` RPO) | Live AWS Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Kubernetes Cluster Failure** | **Local Live (Kind `v1.31.2`)**: Compliant pod deletion & ReplicaSet self-healing (`dr-sim/mlops-dr-sim`) | **RTO: `5s`** (`04:51:35Z` → `04:51:40Z`); **RPO: `0`** (stateless) | **PASS** | **PASS** | **PASS** | **Pending AWS Approval + Staging FIS (`FIS-01`)** |
| **2** | **Application Deployment Failure** | **Local Live (Argo Rollouts)**: Canary `AnalysisRun` failure abort & rollback (`mlops-canary-demo/mlops-canary`) | **RTO: `65s`** total drill (`04:34:15Z` → `04:35:20Z`; **`13s`** from rev-2 update `04:35:07Z` to abort, **`16s`** to canary scale-down `0`); **RPO: `0`** | **PASS** | **PASS** | **PASS** | **Pending AWS Approval + EKS ALB Canary** |
| **3** | **Database Failure** | **Local Healthy + Script Dry-Run**: `atlasidp-postgres` (`postgres:16-alpine`) healthcheck + `dr-failover.sh --dry-run` (all 3 DB modes) | **Simulated RTO: `4m 45s` (`285s`)**; **Simulated RPO: `420 ms` (`0.42s`)** | **PASS (Simulated)** | **PASS (Simulated)** | **PASS (Simulated)** | **Pending AWS Approval + Aurora Failover (`FIS-03`)** |
| **4** | **Primary Region Outage** | **Simulated (`dr-failover.sh --dry-run`)**: End-to-end `ap-south-1` → `ap-southeast-2` (`failover`, `switchover`, `promote-replica`) | **Simulated RTO: `4m 45s` (`285s`)**; **Simulated RPO: `420 ms` (`0.42s`)** | **PASS (Simulated)** | **PASS (Simulated)** | **PASS (Simulated)** | **Pending AWS Approval + Route 53/FIS (`FIS-02`, `FIS-04`)** |
| **5** | **Security Incident** | **Local Live (Kyverno `v1.20.0` + Checkov + Trivy)**: Webhook denial on `non-compliant-test-pod.yaml` (`4` policies); acceptance on `compliant-test-pod.yaml` | **Prevention Latency: `< 1s`** (admission blocked before Pod creation); Checkov `13/13` hard-fail pass; Trivy `0` TF/secret findings | **PASS (Admission)** | **PASS (Admission)** | **PASS (Admission)** | **Pending AWS Approval (GuardDuty / CloudTrail / IAM)** |

---

## 3. Detailed Scenario Verification Reports

---

### Scenario 1: Kubernetes Cluster & Node Failure

- **Reference Runbook & Chaos Spec**: [docs/runbooks/eks-failure.md](docs/runbooks/eks-failure.md), [docs/dr-reports/fis-experiments.json](docs/dr-reports/fis-experiments.json)
- **Failure Scope**: Pod eviction/crash, Managed Node Group (`atlasidp-mumbai-eks-ng`) EC2 termination (`50%` capacity loss), CoreDNS/VPC CNI degradation, or EKS API control-plane unavailability in `ap-south-1`.

#### 1.1 Detection Mechanisms
- **Kubernetes / Prometheus**: `KubeAPIDown`, `KubeNodeNotReady`, `KubeNodeUnreachable`, `KubeDeploymentReplicasMismatch` (on `coredns` or `aws-load-balancer-controller`), `kube_pod_container_status_restarts_total` panel on `mlops-slo-dashboard.json`.
- **AWS CloudWatch / EventBridge / FIS Stop Condition**: `arn:aws:cloudwatch:ap-south-1:123456789012:alarm:atlasidp-mlops-slo-critical` automatically halts chaos experiments on SLO breach (`docs/dr-reports/fis-experiments.json`).
- **Synthetic Health**: Route 53 / ALB `/health` or `/ready` returns `502`/`503`/`504`.

#### 1.2 Recovery Steps
1. **Pod / Single-Node Loss**: Kubernetes `ReplicaSet` / `Rollout` controller immediately reschedules terminated pods onto surviving nodes (`topologySpreadConstraints` across AZs in `gitops/rollouts/mlops-rollout.yaml`).
2. **Unhealthy Node**: Cordon & drain (`kubectl cordon "${NODE_NAME}" && kubectl drain "${NODE_NAME}" --ignore-daemonsets --delete-emptydir-data --force`) and terminate EC2 instance (`aws ec2 terminate-instances --instance-ids "${INSTANCE_ID}" --region ap-south-1`) so EKS Managed Node Group / ASG replaces capacity.
3. **CNI / CoreDNS Degradation**: `kubectl rollout restart daemonset/aws-node -n kube-system` and `kubectl rollout restart deployment/coredns -n kube-system`.
4. **Control Plane Unresponsive `> 10 min`**: Escalate immediately to **Scenario 4 (Regional Failover)** via `./docs/dr-reports/dr-failover.sh --mode failover`.

#### 1.3 Validation Procedure
- `kubectl get nodes -o wide` shows all nodes `Ready`.
- `kubectl get pods -A` shows `kube-system` and workload pods `Running` (`1/1` or `2/2`) with `0` crash-loop restarts.
- `curl -fsS` on `/health` and `/ready` returns `200 OK`.

#### 1.4 Executed Local Verification & Timestamps (`2026-12-09`)
- **Environment**: Local Kind cluster `kind-atlasidp-local` (`kindest/node:v1.31.2`, `Kyverno v1.20.0` enforcing all `5/5` `ValidatingPolicy` rules).
- **Test A — Compliant Workload Pod Self-Healing (`dr-sim/mlops-dr-sim`)**:
  - Deployed `2` replicas of `mlops-service:0.1.0` retagged as `123456789012.dkr.ecr.ap-south-1.amazonaws.com/atlasidp/platform:0.1.0` with full `restricted` securityContext, `readOnlyRootFilesystem: true`, `/tmp` `emptyDir`, CPU/memory requests & limits.
  - **`T_failure`**: `2026-12-09T04:51:35Z` — deleted pod `mlops-dr-sim-6b644d6cff-phtcp` (`kubectl delete pod`).
  - **`T_restored`**: `2026-12-09T04:51:40Z` — replacement pod `mlops-dr-sim-6b644d6cff-nzf7v` passed Kyverno admission, scheduled, started, passed `/ready` probe (`initialDelaySeconds: 5`), and restored `deployment/mlops-dr-sim` `availableReplicas=2` while `mlops-dr-sim-6b644d6cff-ww88k` remained continuously `Running`.
  - **Measured Local Recovery Time**: **`5s`** (cleaned up ephemeral `dr-sim` namespace cleanly after test).
- **Test B — Admission Policy Interaction Discovery (`default/mlops-service`)**:
  - At `2026-12-09T04:46:21Z`, deleting `mlops-service-658dddffb8-2nn6d` (originally created prior to Kyverno installation using local image `mlops-service:0.1.0`) caused Kyverno `restrict-image-registry-and-tag` to block ReplicaSet recreation (`Warning FailedCreate: admission webhook "vpol.validate.kyverno.svc-fail-3506324f" denied the request: Images must be pulled from an approved AWS ECR registry`).
  - **Operational Takeaway**: Any cluster enforcing `restrict-image-registry-and-tag` must deploy workloads exclusively via ECR-rewritten overlays (`gitops/clusters/mumbai/kustomization.yaml` / `sydney`) before node/pod termination occurs, otherwise self-healing ReplicaSet pod recreation is blocked by admission control. Following verification, `default/mlops-service` was restored to `2/2 Running` and all `5/5` Kyverno policies verified `Ready=true`.
- **Live AWS Drill Gap**: `FIS-01` (`aws:eks:pod-delete` 50% + `aws:eks:terminate-nodegroup-instances` 50% on `atlasidp-mumbai-eks-ng` via `docs/dr-reports/fis-experiments.json`) remains **Pending Approved Live AWS Staging Drill**.

---

### Scenario 2: Application Deployment Failure

- **Reference Runbook & Manifests**: [docs/runbooks/application-failure.md](docs/runbooks/application-failure.md), [gitops/rollouts/mlops-rollout.yaml](gitops/rollouts/mlops-rollout.yaml), [gitops/rollouts/analysis-template.yaml](gitops/rollouts/analysis-template.yaml), [observability/alerts/slo-alerts.yaml](observability/alerts/slo-alerts.yaml)
- **Failure Scope**: Bad model/container release causing elevated HTTP `5xx` errors (`>= 0.5%` canary abort threshold / `< 0.995` success ratio), p95 latency breach (`> 350 ms` canary gate), `CrashLoopBackOff`, `OOMKilled`, or `ImagePullBackOff`.

#### 2.1 Detection Mechanisms
- **Argo Rollouts `AnalysisTemplate` (`mlops-canary-slo-check`)**: Continuously queries Prometheus at `1m` intervals (`count: 5`, `failureLimit: 2`) for:
  - `success-rate >= 0.995` (`http_requests_total{status!~"5.."} / total`)
  - `p95-latency-seconds <= 0.35` (`histogram_quantile(0.95, ...)`)
- **Prometheus Multi-Window Burn-Rate Alerts (`observability/alerts/slo-alerts.yaml` & `observability/local/alert-rules.yml`)**:
  - `MLOpsAPISLOBurnRateCritical` (`severity: critical`): `5m` & `1h` error ratios `> 14.4 * 0.001` (`1.44%`) for `2m`.
  - `MLOpsAPISLOBurnRateWarning` (`severity: warning`): `1h` & `6h` error ratios `> 6 * 0.001` (`0.6%`) for `15m`.
  - `MLOpsAPIErrorBudgetExhausted` (`severity: critical`): 30-day remaining error budget `< 0.10` (`< 10%`) for `5m`.

#### 2.2 Recovery Steps
1. **Automated Canary Abort (Zero Human Intervention)**: When `AnalysisRun` exceeds `failureLimit`, Argo Rollouts transitions to `RolloutAborted`, shifts traffic weight back to `mlops-inference-api-stable`, scales stable `ReplicaSet` back to full count, and scales the failed canary `ReplicaSet` down to `0`.
2. **Manual GitOps / Argo CD Rollback**: `argocd app history atlasidp-mlops-mumbai-prod && argocd app rollback atlasidp-mlops-mumbai-prod "${REVISION_ID}"` or revert offending commit in `platform-gitops` (`selfHeal: true`).
3. **OOMKilled / ImagePullBackOff**: Patch resource limits via GitOps PR, verify ECR image digest and IRSA / node role `ecr:GetAuthorizationToken`.

#### 2.3 Validation Procedure
- Rollout reports `RolloutAborted` with stable ReplicaSet at desired healthy replicas (`availableReplicas == spec.replicas`) and faulty canary ReplicaSet scaled to `0`.
- Argo CD reports `Synced` / `Healthy` after GitOps revert; HTTP `5xx` drops `< 0.1%` and p95 latency returns `< 350 ms`.

#### 2.4 Executed Local Verification & Timestamps (`2026-12-09`)
- **Live Argo Rollouts Automated Abort & Rollback (`kind-atlasidp-local`, `argo-rollouts` controller)**:
  - Observed exact controller reconciliation timestamps in `kubectl logs -n argo-rollouts deploy/argo-rollouts`:
    - `2026-12-09T04:34:15Z`: `Rollout mlops-canary-demo/mlops-canary` created (`RolloutUpdated` revision 1, ReplicaSet `mlops-canary-b59c99dcc` scaled `0 -> 2`; `phase: Healthy` at `04:34:19Z`).
    - `2026-12-09T04:35:07Z`: Rollout updated to **revision 2** (`mlops-canary-6fc66cdcf4` scaled `0 -> 1`).
    - `2026-12-09T04:35:13Z`: Stable ReplicaSet `mlops-canary-b59c99dcc` scaled `2 -> 1` during canary step.
    - `2026-12-09T04:35:14Z`: Rollout paused at step 1 (`CanaryPauseStep`) and created background `AnalysisRun` `mlops-canary-6fc66cdcf4-2` (`Status: Running`).
    - `2026-12-09T04:35:20Z`: Metric `pod-health-probe` failed (`failed (1) > failureLimit (0)`) → `AnalysisRunFailed` → **`RolloutAborted`** → Stable ReplicaSet `mlops-canary-b59c99dcc` immediately scaled back up **`1 -> 2`**.
    - `2026-12-09T04:35:23Z`: Failed canary ReplicaSet `mlops-canary-6fc66cdcf4` (revision 2) scaled down **`1 -> 0`**; demo rollout cleaned up at `04:35:26Z`.
  - **Measured Rollback Timing**: **`65s`** end-to-end test cycle (`04:34:15Z` initial deploy to `04:35:20Z` automated abort & stable restoration); **`13s`** from bad revision 2 rollout (`04:35:07Z`) to `RolloutAborted` + stable scale-up (`04:35:20Z`), and **`16s`** to canary scale-down (`04:35:23Z`).
- **Live Local Prometheus SLO Alert Verification (`docker-compose.yml`)**:
  - Queried `http://127.0.0.1:9090/api/v1/alerts` and `/api/v1/targets` on `2026-12-09T04:45Z`:
    - Active targets `mlops-service` (`http://host.docker.internal:18080/metrics`) and `prometheus` both `health: up`.
    - Simulated burn-rate alerts active in Prometheus from `2026-12-09T04:37:38Z`: `MLOpsAPIErrorBudgetExhausted` (`state: firing`, `severity: critical`) and `MLOpsAPISLOBurnRateWarning` (`state: pending`, `severity: warning`); Grafana `11.4.0` healthy (`http://127.0.0.1:3000/api/health`).
- **Live AWS Drill Gap**: Weighted ALB traffic shifting (`20% -> 50% -> 100%`) gated by `mlops-canary-slo-check` against `prometheus-operated.monitoring.svc.cluster.local:9090` in `atlasidp-mumbai-eks` remains **Pending Approved Live AWS Staging Drill**.

---

### Scenario 3: Database Failure

- **Reference Runbook & Terraform**: [docs/runbooks/database-failure.md](docs/runbooks/database-failure.md), [infrastructure/modules/database/main.tf](infrastructure/modules/database/main.tf), [infrastructure/modules/monitoring/main.tf](infrastructure/modules/monitoring/main.tf)
- **Failure Scope**: Primary Aurora PostgreSQL writer instance crash in `ap-south-1`, connection pool exhaustion, elevated cross-region replication lag (`AuroraGlobalDBReplicationLag > 5000 ms`), or complete regional database loss requiring Sydney (`ap-southeast-2`) promotion.

#### 3.1 Detection Mechanisms
- **CloudWatch Alarms (`infrastructure/modules/monitoring/main.tf`)**:
  - `${var.name_prefix}-aurora-high-cpu`: `CPUUtilization > 80%` for `3 x 300s` periods → SNS alert topic (`${var.name_prefix}-alerts`).
  - `${var.name_prefix}-aurora-high-connections`: `DatabaseConnections > threshold` (`default: 100`) for `3 x 300s` periods → SNS alert topic.
  - `AuroraGlobalDBReplicationLag` monitored against `< 60,000 ms` drill target and `< 300,000 ms` 5m SLO (`dr-failover.sh`).
- **Application / DB Errors**: `FATAL: remaining connection slots are reserved`, `connection refused`, or read-only errors when writing to a replica.

#### 3.2 Recovery Steps
1. **Intra-Region Writer Failure (`ap-south-1`)**: Execute `aws rds failover-db-cluster --db-cluster-identifier atlasidp-prod-mumbai-aurora --region ap-south-1` to fail over to the second AZ reader (`primary_db_instance_count = 2` in `production`).
2. **Connection Saturation**: Terminate stale `idle in transaction` sessions (`> 5m`) via `pg_terminate_backend(pid)` and recycle leaking service pods.
3. **Cross-Region DB Promotion (`ap-southeast-2`)**:
   - Planned rotation (zero data loss): `./docs/dr-reports/dr-failover.sh --mode switchover` (`aws rds switchover-global-cluster`).
   - Unplanned regional outage: `./docs/dr-reports/dr-failover.sh --mode failover` (`aws rds failover-global-cluster --allow-data-loss`, falling back to `aws rds remove-from-global-cluster` if `ap-south-1` control plane is unreachable).
   - Standalone RDS replica promotion fallback: `./docs/dr-reports/dr-failover.sh --mode promote-replica` (`aws rds promote-read-replica`).

#### 3.3 Validation Procedure
- Confirm cluster `Status == "available"` and `IsClusterWriter == true` in `ap-southeast-2`.
- Execute `SELECT pg_is_in_recovery();` on promoted writer and confirm result is `f` (read-write primary).
- Confirm `DynamoDB` global table `atlasidp-metadata` (`PAY_PER_REQUEST`, PITR enabled) is `ACTIVE` in `ap-southeast-2`.

#### 3.4 Executed Local Verification & Timestamps (`2026-12-09`)
- **Local PostgreSQL 16 & Redis 7 Persistence / Healthcheck Baseline (`docker-compose.yml`)**:
  - Verified `atlasidp-postgres` (`postgres:16-alpine`, `max_connections=50`, `mem_limit: 256m`, `restart: unless-stopped`, persistent volume `atlasidp-postgres-data`) healthy via `pg_isready` (`Up 21+ minutes`, `/run/postgresql:5432 - accepting connections`) with both `atlasidp` and `backstage` databases initialized (`init-databases.sql`).
  - Verified `atlasidp-redis` (`redis:7-alpine`, `--appendonly yes`, persistent volume `atlasidp-redis-data`) responding `PONG`.
- **DR Automation Database Mode Verification (`docs/dr-reports/dr-failover.sh --dry-run`)**:
  - Executed all 3 modes (`--mode failover` at `2026-12-09T04:43:55Z`; `--mode switchover` and `--mode promote-replica` at `2026-12-09T04:45:25Z`):
    - Verified preflight safety check blocks unplanned `--mode failover` if primary is Healthy (unless `--force` or `--mode switchover`).
    - Verified `AuroraGlobalDBReplicationLag` CloudWatch query and RPO threshold gate (`420 ms` simulated lag vs `60,000 ms` drill target and `300,000 ms` 5m SLO).
    - **Simulated RTO**: **`4m 45s` (`285s`)** | **Simulated RPO**: **`420 ms`**.
- **Live AWS Drill Gap**: Live Aurora writer failover (`FIS-03`) and real `aws rds failover-global-cluster` / `switchover-global-cluster` reconnect timing remain **Pending Approved Live AWS Staging Drill**.

---

### Scenario 4: Primary Region Outage (`ap-south-1` → `ap-southeast-2`)

- **Reference Runbook & Automation**: [docs/runbooks/region-failure.md](docs/runbooks/region-failure.md), [docs/dr-reports/dr-failover.sh](docs/dr-reports/dr-failover.sh), [docs/dr-reports/dr-drill-report.md](docs/dr-reports/dr-drill-report.md)
- **Failure Scope**: Total unavailability of `ap-south-1` (Mumbai) EKS, ALB, Aurora writer, or regional AWS networking/compute requiring full cutover to `ap-southeast-2` (Sydney Warm Standby).

#### 4.1 Detection Mechanisms
- **Route 53 Health Checks (`infrastructure/modules/monitoring/main.tf`)**: Primary HTTPS `/health` probe on port `443` fails `3` consecutive `30s` intervals (`~90s` detection window).
- **AWS Health & External Synthetics**: Regional EKS/RDS/EC2 service event + HTTP probe failure (`!= 200`) on `https://idp.atlasidp.internal/health`.

#### 4.2 Recovery Steps (`docs/dr-reports/dr-failover.sh`)
1. **Step 0 — Baseline `T_failure`**: Capture outage UTC epoch (`--failure-timestamp` or current UTC) and verify AWS identity.
2. **Step 1 — Confirm Primary Degradation**: Query Route 53 failed checkers, HTTP `/health`, and `aws eks describe-cluster --name atlasidp-mumbai-eks --region ap-south-1`.
3. **Step 2 — Validate Data RPO**: Inspect `AuroraGlobalDBReplicationLag` (`< 300,000 ms` 5m SLO / `< 60,000 ms` 1m drill target) and `atlasidp-metadata` DynamoDB replica in `ap-southeast-2`.
4. **Step 3 — Promote Sydney Database**: Run `aws rds failover-global-cluster` (with `remove-from-global-cluster` fallback) targeting `atlasidp-aurora-sydney` and poll until `available` with active writer.
5. **Step 4 — Validate / Override Route 53 DNS**: Verify automatic failover record shift to `ap-southeast-2` ALB (or push explicit Alias `UPSERT` with `--force-dns-override`) and check `dig +short idp.atlasidp.internal`.
6. **Step 5 — Scale & Verify Sydney EKS**: `aws eks update-kubeconfig --region ap-southeast-2 --name atlasidp-sydney-eks`, patch `mlops-inference-api` replicas to `4`, wait for `Ready` pods, inspect `applications -n argocd`, and verify `https://sydney.idp.atlasidp.internal/health` returns `HTTP 200`.
7. **Step 6 — Compute RTO**: Output `RTO = T_restored - T_failure` and exit non-zero if `> 1800s` (`30m` SLO).

#### 4.3 Validation Procedure
- `dig +short idp.atlasidp.internal` resolves to `ap-southeast-2` ALB (`dualstack.atlasidp-sydney-alb-...`).
- `SELECT pg_is_in_recovery();` returns `f` on `atlasidp-aurora-sydney`.
- `atlasidp-sydney-eks` reports `2/2`+ nodes `Ready`, `4/4` `mlops-inference-api` pods `Running` pulling pre-replicated ECR CRR images, Argo CD `Synced`/`Healthy`, and `HTTP 200 OK` on `/health`.

#### 4.4 Executed Local Verification & Timestamps (`2026-12-09`)
- **Command Executed**:
  `bash -n docs/dr-reports/dr-failover.sh && jq empty docs/dr-reports/fis-experiments.json && ./docs/dr-reports/dr-failover.sh --dry-run`
- **Observed Timestamps & Output**:
  - `--mode failover` run at **`2026-12-09T04:43:55Z`**:
    - `Primary Region: ap-south-1 (Status: Failure)`
    - `DR Region: ap-southeast-2 (Cluster: atlasidp-sydney-eks)`
    - `Global DB / Cluster: atlasidp-global-db -> atlasidp-aurora-sydney`
    - **`Simulated RTO: 4m 45s (285s)`** (`PASS (< 15m drill target & < 30m SLO)` and within `< 60m` SLA ceiling)
    - **`Measured DB Lag (RPO): 420 ms`** (`PASS (< 5m SLO / < 1m drill)` and within `< 15m` SLA ceiling)
  - `--mode switchover` (`Primary Status: Healthy`) and `--mode promote-replica` runs at **`2026-12-09T04:45:25Z`** both passed cleanly with **`285s` simulated RTO** and **`420 ms` simulated RPO**.
- **Supporting Static Infrastructure Readiness**:
  - `kubectl kustomize` builds cleanly for both `gitops/clusters/mumbai` and `gitops/clusters/sydney` (`PROJECT_STATUS.md`).
  - `terraform validate` passed across all `14` modules and environments including `production`, `mumbai`, and `sydney` (`PROJECT_STATUS.md`).
- **Live AWS Drill Gap**: Actual cloud control-plane failover timing (Route 53 `3 x 30s` propagation, Aurora global cluster promotion duration, S3/ECR CRR image pull on `atlasidp-sydney-eks`, and `FIS-02`/`FIS-04`) remains **Pending Approved Live AWS Staging Drill**.

---

### Scenario 5: Security Incident & Policy Breach

- **Reference Runbook & Security Docs**: [docs/runbooks/security-incident.md](docs/runbooks/security-incident.md), [SECURITY.md](SECURITY.md), [STRIDE_ANALYSIS.md](STRIDE_ANALYSIS.md), [COMPLIANCE_REPORT.md](COMPLIANCE_REPORT.md)
- **Failure Scope**: Non-compliant/privileged pod submission, untrusted `:latest` container image injection, Terraform IaC encryption/exposure regression, compromised OIDC/IAM role, or anomalous AWS API/Kubernetes runtime activity.

#### 5.1 Detection Mechanisms
- **Admission Control (`security/kyverno/*.yaml`)**: Real-time webhook rejection (`ValidatingPolicy` `validationActions: [Deny]`) + `PolicyViolation` Kubernetes events.
- **Shift-Left CI Gates**: Checkov (`security/checkov/.checkov.yaml`), Trivy (`CRITICAL,HIGH`, `exit-code: "1"`), and GitHub Secret Scanning.
- **AWS Security Detectors (`Security` Delegated Admin Account)**: GuardDuty (`UnauthorizedAccess:IAMUser/MaliciousIPCaller`, `Execution:Kubernetes/ExecInPod`, S3/RDS findings), Organization CloudTrail (`AssumeRoleWithWebIdentity`, `GetSecretValue`), and Security Hub (`FSBP` & `CIS`).

#### 5.2 Recovery Steps
1. **Admission / Supply Chain Breach**: Kyverno blocks unapproved images and privileged pods synchronously; Trivy blocks vulnerable images pre-ECR push; ECR `IMMUTABLE` tags prevent tag overwrite.
2. **IAM / OIDC Compromise**: Attach emergency inline deny policy (`aws iam put-role-policy --role-name "${COMPROMISED_ROLE}" --policy-name EmergencyDenyAll --policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Deny","Action":"*","Resource":"*"}]}'`) and revoke active sessions.
3. **Pod Compromise**: Apply deny-all `NetworkPolicy` to isolate pod for forensics before terminating; redeploy immutable SHA-pinned image via GitOps.
4. **Secret Compromise**: Rotate secret in AWS Secrets Manager and force External Secrets Operator sync (`kubectl annotate externalsecret "${EXTERNAL_SECRET_NAME}" -n mlops-serving force-sync="$(date +%s)"`).

#### 5.3 Validation Procedure
- Confirm non-compliant pods are rejected at admission and zero unauthorized pods/sessions remain active.
- Confirm rotated credentials sync cleanly and `/health` returns `200 OK`.
- Confirm GuardDuty findings are archived/resolved and Checkov/Trivy CI gates return green.

#### 5.4 Executed Local Verification & Timestamps (`2026-12-09`)
- **Live Kyverno Admission Rejection & Acceptance (`kind-atlasidp-local`, `Kyverno v1.20.0`, `5/5` `ValidatingPolicy` `Ready=true`)**:
  - Observed `PolicyViolation` events (`~04:34Z` / `04:44Z`) and direct `kubectl apply --dry-run=server` verification at `2026-12-09T04:44Z`:
    - **Non-Compliant Pod Rejected (`security/kyverno/examples/non-compliant-test-pod.yaml`)**:
      - `Error from server: admission webhook "vpol.validate.kyverno.svc-fail-3506324f" denied the request:`
        1. `require-non-root-and-no-privileged`: *"Running as root is not allowed. Set securityContext.runAsNonRoot to true at the pod or container level."*
        2. `require-resource-limits`: *"CPU and memory resource requests and limits are required for all containers."*
        3. `require-security-context`: *"Privilege escalation is disallowed. All containers must explicitly set securityContext.allowPrivilegeEscalation to false."*
        4. `restrict-image-registry-and-tag`: *"Images must be pulled from an approved AWS ECR registry (`*.dkr.ecr.{ap-south-1,ap-southeast-2,us-east-1}.amazonaws.com/*`)."*
    - **Compliant Pod Accepted (`security/kyverno/examples/compliant-test-pod.yaml`)**:
      - Output: `pod/compliant-test-pod created (server dry run)` (and earlier live apply `04:34Z` passed admission and `Scheduled` onto `atlasidp-local-control-plane`).
- **Live Shift-Left IaC, Secret & SCP Checks**:
  - `checkov 3.4.14` (`checkov --config-file security/checkov/.checkov.yaml -d infrastructure`): **`690` passed, `43` advisory non-hard-fail, `0` skipped, Exit Code `0`** (`13/13` `hard-fail-on` controls green, including `CKV_AWS_7`, `CKV_AWS_38`, `CKV_AWS_39`, `CKV_AWS_58`, `CKV_AWS_158`).
  - `trivy 0.77.0` (`COMPLIANCE_REPORT.md`): **`0` Terraform misconfigurations, `0` hardcoded secrets** across repository.
  - AWS Organizations SCP JSONs (`security/scp/deny-unauthorized-regions.json`, `security/scp/deny-public-s3-and-unencrypted.json`) validated (`jq empty`).
- **Live AWS Drill Gap**: Live GuardDuty incident generation/containment (`EmergencyDenyAll`), CloudTrail event forensics, OU SCP attachment tests, and Secrets Manager rotation remain **Pending Approved Live AWS Staging Drill**.

---

## 4. Known Gaps, Findings & Live AWS Drill Prerequisites

### 4.1 Findings Identified During Local Testing
1. **Kyverno Policy Rollout Ordering (`Scenario 1`)**: Pre-existing workloads using local non-ECR tags (`mlops-service:0.1.0`) pass initial deploy before Kyverno is installed, but subsequent pod replacement fails at the admission webhook (`restrict-image-registry-and-tag`). **Action**: Always deploy workloads via regional ECR Kustomize overlays (`gitops/clusters/{mumbai,sydney}`) in clusters running Kyverno.
2. **EKS IMDSv2 & Checkov Advisory Items (`Scenario 5` / `COMPLIANCE_REPORT.md`)**: [infrastructure/modules/eks/main.tf](infrastructure/modules/eks/main.tf) should add an explicit `aws_launch_template` enforcing IMDSv2 (`http_tokens = "required"`, `http_put_response_hop_limit = 1`) before production EKS apply, and [gitops/argocd/mlops-application.yaml](gitops/argocd/mlops-application.yaml) should target regional Kustomize overlays (`gitops/clusters/mumbai` and `gitops/clusters/sydney`) instead of raw `gitops/rollouts`.
3. **Simulated vs. Measured Cloud Wait (`Scenarios 3–4`)**: `dr-failover.sh --dry-run` models an estimated `285s` (`4m 45s`) cloud failover window; real AWS Route 53 TTL propagation (`60s`–`90s`), Aurora `failover-global-cluster` promotion (`~60s`–`120s`), and Sydney EKS node scale-up (`~60s`–`180s`) must be measured live in an isolated non-prod drill.

### 4.2 Mandatory Gate Checklist Before Executing Live AWS Multi-Region / FIS Drills

All five conditions below are **required** before running any live cloud DR or FIS drill:

- [ ] **AWS Authentication Active**: `aws login` completed and `aws sts get-caller-identity` returns the approved non-production (`Staging`) account.
- [ ] **Explicit User & FinOps Approval**: Pre-deploy cost estimate reviewed (`FINOPS_REPORT.md`: `~$2.30–$3.50` for a 4-hour 2-region drill window with immediate teardown, vs `~$320–$480/mo` if left 24/7) and AWS Budgets (`50%`, `80%`, `100%`) active.
- [ ] **Isolated Non-Production Target**: Target EKS/Aurora/Route 53 resources verified as `Staging` / non-prod (`Environment=staging` or `Environment=dr-drill`), never unapproved production traffic.
- [ ] **AWS FIS Safety Guardrails Active**: CloudWatch stop-condition alarm (`atlasidp-mlops-slo-critical`) and IAM least-privilege role (`AtlasIDP-FISExperimentRole`) deployed and verified.
- [ ] **Immediate Post-Drill Teardown**: Execute `terraform destroy` cleanup checklist (`FINOPS_REPORT.md` Section 7) immediately after recording real `T_failure`, `T_restored`, and `AuroraGlobalDBReplicationLag` timestamps back into `docs/dr-reports/dr-drill-report.md`.
