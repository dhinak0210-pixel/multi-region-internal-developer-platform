# AtlasIDP — 5-Minute Live Demo & MNC Interview Walkthrough

Use this guide to deliver a crisp **5-minute live architecture + terminal demonstration** followed by structured answers to the **8 key MNC Staff/Senior Platform, DevOps & SRE interview questions**.

---

## Part 1: 5-Minute Live Demo Script

### Pre-Demo Terminal Setup (Run 1 Minute Before Screen Share)

```bash
cd applications/mlops-service
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 -m pytest -v
cd ../..
```

---

### Segment 1 (0:00 – 0:45) | Executive Architecture & Multi-Account Governance

**Talking Points:**
- AtlasIDP solves developer cognitive load and regional resilience for MLOps teams: *"Build once. Deploy anywhere. Recover automatically."*
- We run a **6-account / 3-OU AWS Organizations Landing Zone** (`Management`, `Security`, `Shared Services`, `Development`, `Staging`, `Production`) with SCP guardrails blocking unauthorized regions and unencrypted/public S3.
- Workloads run **Active-Passive (Warm Standby)** across `ap-south-1` (Mumbai Primary) and `ap-southeast-2` (Sydney DR), balancing `< 30 min` RTO and `< 5 min` RPO SLOs with an estimated **`$2,206/mo`** FinOps footprint.

**Commands / Visuals to Show:**
```bash
# Show architecture diagrams & SLO table
sed -n '1,120p' docs/architecture/architecture.md

# Show organization-level SCP region & S3 guardrails
cat security/scp/deny-unauthorized-regions.json
cat security/scp/deny-public-s3-and-unencrypted.json
```

---

### Segment 2 (0:45 – 1:45) | Self-Service Developer Portal & Local MLOps Vertical Slice

**Talking Points:**
- Instead of filing Jira tickets for Terraform, IAM, or Helm boilerplate, developers select the **`create-mlops-service`** Backstage template (`platform/templates/mlops-service/template.yaml`).
- Backstage renders a Golden Path repository with FastAPI inference, unit tests, non-root `Dockerfile`, Kubernetes manifests, Prometheus `/metrics`, and `catalog-info.yaml`.

**Live Commands:**
```bash
# 1. Inspect Backstage Golden Path parameters
head -n 65 platform/templates/mlops-service/template.yaml

# 2. Run the MLOps service locally and verify unit tests + endpoints
(cd applications/mlops-service && .venv/bin/python -m pytest -v)

# Start API in background for live curl checks
(cd applications/mlops-service && .venv/bin/uvicorn app.main:app --port 8000 >/tmp/mlops-demo.log 2>&1 &)
sleep 2

curl -s http://localhost:8000/health | jq .
curl -s -X POST http://localhost:8000/predict \
  -H 'Content-Type: application/json' \
  -d '{"features":[0.8,0.5,0.2]}' | jq .
curl -s http://localhost:8000/metrics | grep -E 'http_requests_total|http_request_duration_seconds_count'
pkill -f "uvicorn app.main:app" || true
```

---

### Segment 3 (1:45 – 2:45) | Zero-Secret CI/CD, Policy-as-Code & Progressive Canary GitOps

**Talking Points:**
- CI (`.github/workflows/mlops-ci.yml`) eliminates static AWS access keys via **GitHub Actions OIDC (`id-token: write`)**, validates Terraform with **Checkov**, scans images with **Trivy**, and pushes immutable SHA tags to ECR in `ap-south-1` with automated CRR to `ap-southeast-2`.
- **Kyverno** enforces non-root pods, CPU/memory limits, and approved ECR registries (`!*:latest`).
- **Argo CD `ApplicationSet`** syncs both `mumbai-prod` and `sydney-prod`, while **Argo Rollouts** automates `20% -> 50% -> 100%` canary promotion gated by Prometheus SLIs (`>= 99.5%` success, `<= 350 ms` p95 latency).

**Live Commands:**
```bash
# Show zero-secret OIDC CI pipeline & Trivy scan
cat .github/workflows/mlops-ci.yml

# Show Kyverno supply-chain & security policies
head -n 45 security/kyverno/restrict-image-registry-and-tag.yaml

# Show multi-region ApplicationSet + Canary AnalysisTemplate
cat gitops/argocd/mlops-application.yaml
cat gitops/rollouts/analysis-template.yaml
```

---

### Segment 4 (2:45 – 3:45) | SLO Observability & Multi-Window Burn-Rate Alerts

**Talking Points:**
- Static error alerts either page too late or wake engineers on transient 30-second blips.
- We implement Google SRE **multi-window burn-rate alerts** (`observability/alerts/slo-alerts.yaml`) protecting our **`99.9%` availability SLO (`0.1%` / 43.2 min monthly error budget)**:
  - **Critical (`14.4x` burn)** across `5m` and `1h` windows (catches fast outages consuming 2% of monthly budget in 1 hour).
  - **Warning (`6x` burn)** across `1h` and `6h` windows (catches slow regressions).
  - **Error Budget Exhaustion (`< 10%` remaining)** triggers release freezes.

**Live Commands:**
```bash
cat observability/alerts/slo-alerts.yaml
```

---

### Segment 5 (3:45 – 5:00) | Chaos Engineering (AWS FIS) & Live DR Failover Dry-Run

**Talking Points:**
- Disaster recovery is tested, not assumed. Our AWS FIS template (`docs/dr-reports/fis-experiments.json`) injects pod deletion and 50% node-group termination with CloudWatch SLO stop conditions.
- When `ap-south-1` fails, `./docs/dr-reports/dr-failover.sh` verifies primary failure, checks `AuroraGlobalDBReplicationLag` for RPO compliance, promotes Sydney Aurora (`failover-global-cluster`), validates Route 53 DNS, scales Sydney EKS (`atlasidp-sydney-eks`), and computes exact **`RTO = T_restored - T_failure`**.

**Live Commands:**
```bash
# 1. Validate FIS chaos experiment template JSON
jq . docs/dr-reports/fis-experiments.json

# 2. Execute end-to-end DR failover dry-run and inspect measured RTO output
chmod +x docs/dr-reports/dr-failover.sh
./docs/dr-reports/dr-failover.sh --dry-run
```

---

## Part 2: 8 Key MNC Interview Questions & Walkthrough Answers

### Q1. Why did you choose Active-Passive (Warm Standby) over Active-Active across `ap-south-1` and `ap-southeast-2`?
- **Answer:** Active-Active introduces multi-master PostgreSQL write conflicts, cross-region distributed locking latency (~120–150 ms RTT between Mumbai and Sydney), and nearly doubles always-on compute spend. Warm Standby (`docs/adr/002-active-passive-multi-region.md`) keeps a single writer in `ap-south-1` with storage-level async replication (`< 1 s` typical lag) to Aurora Secondary in `ap-southeast-2`, DynamoDB Global Tables (`atlasidp-metadata`), and S3/ECR CRR. It satisfies our **`< 30 min` RTO / `< 5 min` RPO SLO** (and `< 15 min` / `< 1 min` internal drill target) while keeping total spend around **`$2,206/mo`** (`$703/mo` in DR vs. `$1,503/mo` in Primary per `docs/finops-report.md`).
- **Verify:** `cat docs/adr/002-active-passive-multi-region.md`

---

### Q2. Why Terraform over Crossplane for AWS infrastructure, and where do you draw the Terraform vs. Argo CD boundary?
- **Answer:** We enforce a strict separation of control planes (`docs/adr/001-terraform-over-crossplane.md`): **Terraform** owns foundational AWS primitives (VPCs, Transit Gateways, EKS control planes, IAM/IRSA, ECR/S3 CRR, DynamoDB, Aurora Global DB) because Terraform avoids the bootstrap chicken-and-egg problem and produces explicit, reviewable `terraform plan` diffs before destructive DB/VPC changes. **Argo CD** owns everything *inside* Kubernetes (namespaces, Kyverno policies, Helm charts, `Rollout` CRDs, `PrometheusRule` alerts). State is locked in S3 + DynamoDB (`infrastructure/environments/mumbai/backend.tf`).
- **Verify:** `cat docs/adr/001-terraform-over-crossplane.md && cat infrastructure/environments/mumbai/main.tf`

---

### Q3. How does your 6-account / 3-OU Landing Zone implement defense-in-depth from Org level down to Pod runtime?
- **Answer:** Defense-in-depth spans 5 layers mapped in our STRIDE Threat Model (`docs/threat-model/stride.md`):
  1. **AWS Organizations SCPs (`security/scp/`)**: Restrict regions (`ap-south-1`, `ap-southeast-2`, `us-east-1`), forbid disabling S3 Public Access Block, and enforce TLS + KMS/AES256 on S3 writes across the `Security`, `Shared Services`, and `Workloads` OUs.
  2. **IaC Static Gate (`security/checkov/.checkov.yaml`)**: Hard-fails PRs on unencrypted EKS etcd secrets (`CKV_AWS_58`), public EKS endpoints (`CKV_AWS_38`, `CKV_AWS_39`), disabled control-plane logs (`CKV_AWS_37`), missing IMDSv2 (`CKV_AWS_79`, `CKV_AWS_341`), and missing KMS rotation (`CKV_AWS_7`).
  3. **CI/CD Identity & Image Integrity (`.github/workflows/mlops-ci.yml`)**: Zero static IAM keys—GitHub OIDC (`sts:AssumeRoleWithWebIdentity` scoped to `sub`/`aud`) + Trivy CVE scan + immutable SHA tags.
  4. **Kubernetes Admission (`security/kyverno/`)**: Enforces `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, mandatory CPU/memory limits, and approved regional ECR registries without `:latest`.
  5. **Node/Pod Runtime Isolation**: IMDSv2 (`HttpPutResponseHopLimit=1`) + per-ServiceAccount IRSA + EKS KMS envelope encryption.
- **Verify:** `cat docs/threat-model/stride.md && cat security/checkov/.checkov.yaml`

---

### Q4. How does Backstage prevent "Golden Path drift" and eliminate AWS credential sprawl for developers?
- **Answer:** Backstage (`platform/templates/mlops-service/template.yaml`) exposes curated opinionated parameters (region constrained to `ap-south-1 | ap-southeast-2`, deployment strategy `canary | rolling`, resource defaults) and stamps out a compliant FastAPI + Helm + Prometheus + CI skeleton with `catalog-info.yaml`. Developers never create IAM users or access keys: CI authenticates via OIDC federation (`id-token: write`), runtime pods use IRSA (`serviceAccountName: mlops-inference-sa`), and secrets are synced from AWS Secrets Manager via External Secrets Operator (`docs/runbooks/security-incident.md`).
- **Verify:** `cat platform/templates/mlops-service/template.yaml && cat applications/mlops-service/catalog-info.yaml`

---

### Q5. Walk through how Argo CD and Argo Rollouts execute a progressive canary deployment and automatically roll back a bad ML model release.
- **Answer:** Argo CD `ApplicationSet` (`gitops/argocd/mlops-application.yaml`) uses a list generator to deploy `gitops/clusters/{{.overlay}}` (`mumbai` and `sydney` overlays in `mlops-production`) with `selfHeal: true` and `prune: true`. Inside the cluster, `Rollout` (`gitops/rollouts/mlops-rollout.yaml`) routes ALB weights `20%` (5m pause) -> `50%` (10m pause) -> `100%`. Starting at step 1, `AnalysisTemplate` (`gitops/rollouts/analysis-template.yaml`) queries Prometheus every minute across 5 samples: `success-rate >= 0.995` and `p95-latency <= 0.35s`. After `failureLimit: 2`, Argo Rollouts automatically aborts the canary, shifts 100% weight back to `mlops-inference-api-stable`, and leaves production protected.
- **Verify:** `cat gitops/rollouts/mlops-rollout.yaml && cat gitops/rollouts/analysis-template.yaml`

---

### Q6. Why use multi-window, multi-burn-rate SLO alerts instead of static threshold alerts (e.g., `5xx > 1% for 5m`)?
- **Answer:** Static thresholds fail at both ends: tight thresholds page on noisy micro-spikes, while loose thresholds miss slow leaks until the 30-day error budget is gone. With a **`99.9%` availability SLO** (`0.1%` = 43.2 min monthly budget), `observability/alerts/slo-alerts.yaml` implements Google SRE multi-window alerts:
  - **Page immediately (`14.4x` burn)** only when *both* `5m` and `1h` windows exceed `1.44%` error ratio (consuming 2% of monthly budget in 1 hour—no false positives from recovered spikes).
  - **Ticket/Warn (`6x` burn)** when *both* `1h` and `6h` exceed `0.6%` error ratio (catches chronic degradation).
  - **Budget Freeze (`< 10%` remaining)** alerts when 30-day remaining error budget falls below 10%, enforcing reliability work before new feature releases.
- **Verify:** `cat observability/alerts/slo-alerts.yaml`

---

### Q7. Walk through a full `ap-south-1` -> `ap-southeast-2` regional failover. How do you ensure data integrity (RPO) and prove RTO?
- **Answer:** Following `docs/runbooks/region-failure.md` and automated by `docs/dr-reports/dr-failover.sh`:
  1. **Detect (`T_failure`)**: Route 53 ALB health check fails `3 x 30s` intervals (~90s) and triggers DNS failover evaluation.
  2. **Validate RPO**: Script checks `AuroraGlobalDBReplicationLag` in CloudWatch against the `< 5 min` SLO (`< 1 min` drill target) and confirms DynamoDB global replica (`atlasidp-metadata`) + S3/ECR CRR availability.
  3. **Promote DB**: Executes `aws rds failover-global-cluster --allow-data-loss` targeting Sydney (`ap-southeast-2`)—or `aws rds switchover-global-cluster` for zero-data-loss planned drills, falling back to `remove-from-global-cluster` if the Mumbai control plane is unreachable—and verifies `pg_is_in_recovery() == f`.
  4. **Verify DNS & EKS**: Confirms Route 53 resolves to Sydney ALB (`dig +short`), updates kubeconfig to `atlasidp-sydney-eks`, scales `mlops-inference-api` warm-standby pods to full capacity, checks Argo CD `Synced`/`Healthy`, and probes `/health` for `200 OK`.
  5. **Measure RTO**: Captures `T_restored` and calculates `RTO = T_restored - T_failure` against the `< 30 min` SLO (`< 15 min` drill target).
- **Verify:** `./docs/dr-reports/dr-failover.sh --dry-run && ./docs/dr-reports/dr-failover.sh --mode switchover --dry-run`

---

### Q8. How do you control cloud costs in a multi-region EKS + Aurora platform without sacrificing DR readiness?
- **Answer:** We embed FinOps into Terraform, Kubernetes, and AWS Budgets (`docs/finops-report.md`):
  - **Warm Standby Sizing**: `ap-southeast-2` runs minimal worker nodes (`$180/mo` vs. `$650/mo` in `ap-south-1`), scaling only on failover—saving ~`$470/mo` on DR compute while keeping control plane and data replication warm.
  - **Spot & Graviton Compute**: Stateless `workload-ng` nodes leverage EC2 Spot (up to 70% savings) and AWS Graviton (`m6g`/`r6g`) for EKS and Aurora PostgreSQL.
  - **Network & Storage Savings**: Gateway/Interface VPC Endpoints (S3, ECR, Secrets Manager) eliminate NAT Gateway per-GB charges; S3 Lifecycle policies tier older logs/artifacts.
  - **Policy & Cost Attribution**: Terraform `default_tags` enforce `Project`, `Environment`, `Owner`, `CostCenter`, and `ManagedBy`; Kyverno `require-resource-limits` prevents over-provisioned pods; AWS Budgets alert at **80%** and **100%** spend thresholds.
- **Verify:** `cat docs/finops-report.md && cat security/kyverno/require-resource-limits.yaml`
