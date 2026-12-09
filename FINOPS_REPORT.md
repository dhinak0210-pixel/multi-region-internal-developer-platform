# AtlasIDP FinOps Governance & Cost Report

> **Report Date**: `2026-12-09`  
> **Prepared By**: FinOps (`Agent 9`), SRE (`Agent 8`), and QA & Release (`Agent 10`)  
> **Active Cost Mode**: **Zero-Cost Policy Active — Local Phases 1–8 (`$0.00` Actual AWS Spend)**  
> **Canonical Sources**: [docs/finops-report.md](docs/finops-report.md), [PROJECT_STATUS.md](PROJECT_STATUS.md), [infrastructure/README.md](infrastructure/README.md), [infrastructure/environments/](infrastructure/environments/)

---

## 1. Executive Financial Summary

AtlasIDP enforces **Zero-Cost Local-First Engineering**: every application, Kubernetes, GitOps, admission security, and observability capability is built and verified locally on zero-cost open-source software before any billable AWS infrastructure is provisioned.

| Cost Category | Scope & Topology | Amount (`USD`) | Billing Basis & Verification Status |
| :--- | :--- | :--- | :--- |
| **Actual Cost (To Date)** | Local Phases 1–8 (`Docker`, `Kind`, `Compose`, `Terraform CLI`, `Checkov`, `Trivy`, `Pytest`) | **`$0.00 / month`** | **Verified**: `aws sts get-caller-identity` confirms no authenticated AWS session (`NoCredentials`); zero cloud resources deployed. |
| **Estimated Monthly Cost (1-Region Minimal Sandbox)** | `dev` / 1-Region Test in `ap-south-1` (`1x EKS`, `1–2x t3.medium`, `1x db.t4g.medium`, `1x NAT GW`) | **`$150 – $240 / month`** *(24/7)* **`~$1.15 / 4-hr drill`** | Derived from `infrastructure/environments/dev` (`monthly_budget_limit_usd = $300`) & `PROJECT_STATUS.md`; **DO NOT leave 24/7** without teardown. |
| **Estimated Monthly Cost (2-Region DR Test Sandbox)** | Minimal 2-Region Test (`ap-south-1` + `ap-southeast-2` scaled down for DR drills) | **`$320 – $480 / month`** *(24/7)* **`~$2.30 – $3.50 / 4-hr drill`** | Derived from `PROJECT_STATUS.md` Section 4; temporary drill window only, followed by immediate `terraform destroy`. |
| **Estimated Monthly Cost (2-Region Production)** | `ap-south-1` Active (`m6i.large` + `2x db.r6g.large`) + `ap-southeast-2` Warm Standby (`t3.medium` + `1x db.r6g.large`) | **`$2,206 / month`** (`$1,503` Primary + `$703` DR) | Aligned with `docs/finops-report.md` and `infrastructure/environments/production` (`monthly_budget_limit_usd = $2,200`, `mumbai = $1,500`, `sydney = $750`). |
| **Avoided Cost (Local-First + Architecture)** | Local development savings (vs 1-region/2-region AWS during dev) + Warm Standby & Spot/Graviton design savings | **`$150 – $2,206 / month` avoided** during build; **`~$470 / month`** ongoing DR compute savings | Zero AWS runtime burn during Phases 1–8; Warm Standby + Spot + Graviton + VPC Endpoints eliminate ~40–65% vs naive Active-Active On-Demand. |
| **Projected Annual Cost** | Current Local Mode (`$0/yr`) vs 1-Region Sandbox (`~$1,800–$2,880/yr` if 24/7) vs 2-Region Production | **`$0.00 / year`** *(local)* / **`$26,472 / year`** *(2-Region Prod 24/7)* | Production run-rate reducible to **`~$18,500 – $21,200 / year`** via 1-year Compute/RDS Savings Plans once steady-state. |

---

## 2. Actual Cost Breakdown (Current Local Phase: `$0.00`)

All active workloads verified during Phases 1–8 execute strictly on local host resources (`12 GiB` host RAM, `Ubuntu 26.04.1 LTS`, `Docker 29.1.3`, `kind v0.25.0`):

| Local Component | Runtime / Image | Actual AWS Cost | Actual Local Footprint |
| :--- | :--- | :--- | :--- |
| **Local Kubernetes Cluster** | `kind-atlasidp-local` (`kindest/node:v1.31.2`) + `mlops-service:0.1.0` (`2/2`) + `Kyverno v1.20.0` + `Argo Rollouts` | **`$0.00`** | Host Docker container (`atlasidp-local-control-plane`) |
| **Relational Database & Cache** | `atlasidp-postgres` (`postgres:16-alpine`), `atlasidp-redis` (`redis:7-alpine`) | **`$0.00`** | `docker-compose.yml` (`256M` / `128M` mem limits) |
| **Observability & SLO Engine** | `atlasidp-prometheus` (`prom/prometheus:v2.55.0`), `atlasidp-grafana` (`grafana/grafana:11.4.0`) | **`$0.00`** | `docker-compose.yml` (`384M` / `256M` mem limits) |
| **IaC & DevSecOps Tooling** | `terraform v1.9.8` (`validate` only), `checkov 3.4.14`, `trivy 0.77.0`, `ruff`, `pytest` | **`$0.00`** | Local CLI execution (`~/.local/bin/`, `.venv/`) |
| **Backstage IDP Stack** | `platform/backstage/` (`app-config.yaml`, `template.yaml`, `catalog-entities.yaml`) | **`$0.00`** | Local files & Jinja/pytest validation |
| **AWS Account Billing** | Unauthenticated (`aws sts get-caller-identity` → `NoCredentials`) | **`$0.00`** | Zero cloud resources provisioned |

---

## 3. Estimated Monthly Cost Models (AWS Cloud Topologies)

> **Pricing Disclaimer**: Estimates below use standard AWS public on-demand/hybrid list rates for `ap-south-1` (Mumbai) and `ap-southeast-2` (Sydney) over a `730-hour` month, matching the instance classes and counts configured in `infrastructure/environments/{dev,staging,mumbai,sydney,production}/variables.tf` and `docs/finops-report.md`.

### 3.1 Model A — Minimal 1-Region AWS Sandbox (`dev` Stack, `ap-south-1`)

Matches `infrastructure/environments/dev/variables.tf` (`eks_desired_size = 1`–`2`, `t3.medium`, `db_instance_count = 1`, `db.t4g.medium`, `log_retention_days = 7`, `monthly_budget_limit_usd = $300`) and `PROJECT_STATUS.md`:

| Cost Driver | Resource Specification (`ap-south-1`) | Est. Monthly (`24/7`) | Ephemeral `4-Hr` Drill Window |
| :--- | :--- | :--- | :--- |
| **EKS Control Plane** | `1x` cluster (`atlasidp-dev-eks`, `$0.10/hr x 730h`) | `$73.00` | `$0.40` |
| **EKS Worker Nodes** | `1–2x t3.medium` (`~$0.0416/hr` On-Demand; `~70%` less on Spot) | `$30.37 – $60.74` | `$0.17 – $0.33` |
| **Aurora PostgreSQL** | `1x db.t4g.medium` (`~$0.073/hr` + ~20 GB storage & I/O) | `$53.29 – $58.00` | `$0.29` |
| **NAT Gateway & Transfer** | `1x` NAT Gateway (`$0.045/hr x 730h = $32.85` + data processing) | `$32.85 – $40.00` | `$0.18` |
| **KMS CMKs, S3, ECR, Logs** | `6x` KMS CMKs (`$1/mo` each), minimal S3/ECR storage, 7d CW logs | `$8.00 – $12.00` | `$0.10` |
| **Total 1-Region Sandbox** | **Single-Region Functional Smoke Test (`dev`)** | **`~$197 – $244 / mo`** *(Spot-optimized: `~$150/mo`)* | **`~$1.14 – $1.30 / drill`** |

### 3.2 Model B — Minimal 2-Region DR Test Sandbox (`ap-south-1` + `ap-southeast-2`)

Matches `PROJECT_STATUS.md` Section 4 (`~$320 – $480 / month` if left running 24/7; designed strictly for temporary Phase 9–10 DR verification with immediate `terraform destroy`):

| Cost Driver | Dual-Region Minimal Sizing | Est. Monthly (`24/7`) | Ephemeral `4-Hr` DR Drill |
| :--- | :--- | :--- | :--- |
| **EKS Control Planes (x2)** | `atlasidp-mumbai-eks` + `atlasidp-sydney-eks` | `$146.00` | `$0.80` |
| **EKS Worker Nodes (x2 Regions)** | `1–2x t3.medium` Mumbai + `1x t3.medium` Sydney | `$60.74 – $91.11` | `$0.33 – $0.50` |
| **Aurora Global DB (Minimal)** | `2x db.t4g.medium` across Primary + DR | `$106.58 – $120.00` | `$0.58 – $0.66` |
| **NAT Gateways (x2) + ALB/R53** | `2x` NAT GWs (`~$65.70`) + test ALBs/health checks | `$75.00 – $95.00` | `$0.41 – $0.52` |
| **CRR Transfer, S3, ECR, KMS, Logs** | Cross-region replication (`~$0.02/GB`), KMS keys, CW logs | `$15.00 – $28.00` | `$0.18 – $0.30` |
| **Total 2-Region DR Sandbox** | **Temporary Multi-Region Failover / FIS Window** | **`~$403 – $480 / mo`** *(Spot-optimized: `~$320/mo`)* | **`~$2.30 – $2.78 / drill`** |

### 3.3 Model C — Full 2-Region Production (`ap-south-1` Active + `ap-southeast-2` Warm Standby)

Matches [docs/finops-report.md](docs/finops-report.md) and `infrastructure/environments/production/variables.tf` (`3x m6i.large` primary, `1x t3.medium` DR warm standby, `2x db.r6g.large` primary Aurora, `1x db.r6g.large` DR Aurora, `90d` logs, `monthly_budget_limit_usd = $2,200`):

| Component | Primary (`ap-south-1` Active) | Secondary (`ap-southeast-2` Warm Standby) | Monthly Total (Est.) |
| :--- | :--- | :--- | :--- |
| **EKS Control Plane** | `$73` | `$73` | **`$146`** |
| **EKS Worker Nodes** | `$650` (On-Demand + Spot `m6i.large` / workload pool) | `$180` (Minimal warm standby, scales only on failover) | **`$830`** |
| **Aurora PostgreSQL Global DB** | `$420` (`2x db.r6g.large` writer + reader + storage/I/O) | `$280` (`1x db.r6g.large` read-only secondary + storage) | **`$700`** |
| **Networking (NAT GW, ALB, TGW / CRR)** | `$210` | `$120` | **`$330`** |
| **Observability (AMP, AMG, CloudWatch)** | `$150` (`90d` KMS-encrypted logs + metrics) | `$50` | **`$200`** |
| **Total Estimated Monthly Spend** | **`$1,503`** | **`$703`** | **`$2,206 / month`** |

> **Staging Stack Reference (`infrastructure/environments/staging`)**: Single-region `ap-south-1` pre-prod (`2x t3.large`, `1x db.r6g.large`, `14d` logs) has a configured budget ceiling of **`$750 / month`** (`~$580–$700/mo` estimated 24/7; **`~$210–$250/mo`** under automated 12x5 weekday-only scheduling).

---

## 4. Avoided Cost & Architecture Efficiency Analysis

### 4.1 Local-First Development Cost Avoidance (Phases 1–8)

By executing application tests, container builds, Kubernetes manifests, Kyverno policy enforcement, Argo Rollouts canary rollback, Prometheus/Grafana burn-rate alerting, Terraform static validation, and DR dry-runs locally:

- **Monthly Cloud Burn Avoided vs. 1-Region Sandbox**: **`$150 – $240 / month`** (`$5 – $8 / day`)
- **Monthly Cloud Burn Avoided vs. 2-Region DR Test Stack**: **`$320 – $480 / month`** (`$10.70 – $16 / day`)
- **Monthly Cloud Burn Avoided vs. 2-Region Production**: **`$2,206 / month`** (`~$73.50 / day`, equivalent to **`$26,472 / year`** annualized run-rate)

### 4.2 Architectural Cost Optimization Levers Built Into AtlasIDP

1. **Active-Passive Warm Standby (`ADR-002`)**: Keeping `ap-southeast-2` at minimal node count (`$180/mo` vs `$650/mo` symmetric primary compute) saves **`~$470 / month` (`~$5,640 / year`)** on DR worker nodes while preserving `< 30m` RTO and `< 5m` RPO.
2. **EC2 Spot + AWS Graviton (`r6g` / `m6g` / `t4g`)**: Stateless workload node pools target Spot instances (up to **70%** compute savings vs On-Demand), while Aurora uses Graviton2 (`db.r6g.large`, `db.t4g.medium`) for ~20% better price-performance.
3. **VPC Endpoints & S3 Lifecycle Tiering**: S3 Gateway / ECR Interface VPC Endpoints prevent NAT Gateway `$0.045/GB` data-processing charges on container pulls and model artifact transfers; S3 lifecycle rules in `infrastructure/modules/s3-replication/main.tf` and `backend-bootstrap/main.tf` transition noncurrent versions to `STANDARD_IA` after `30` days and expire after `365` days.
4. **Kyverno `ResourceQuota` & Mandatory Limits**: `security/kyverno/require-resource-limits.yaml` and `require-namespace-quota.yaml` (`8` CPU / `16Gi` RAM requests cap per namespace) prevent runaway tenant pod over-provisioning from triggering unneeded EKS node-group scale-out.

---

## 5. Projected Annual Cost Comparison

| Deployment Scenario | Monthly Est. | Projected Annual (`12 Months`) | Optimization Potential & Strategy |
| :--- | :--- | :--- | :--- |
| **Local Zero-Cost Phase (Current)** | `$0` | **`$0.00 / year`** | Maintain for all app, Helm, Kyverno, and Terraform static work. |
| **1-Region Dev Sandbox (Ephemeral 4h/wk Drills)** | `~$5` | **`~$60 / year`** | Spin up via `terraform apply` for test window → immediate `terraform destroy`. |
| **1-Region Dev Sandbox (Always-On 24/7)** | `$150 – $240` | **`$1,800 – $2,880 / year`** | Avoid 24/7 dev clusters; use `eks_desired_size=0` off-hours if kept persistent. |
| **Staging (`ap-south-1`, 12x5 Weekday Schedule)** | `~$250` | **`~$3,000 / year`** | Down from `$750/mo` (`$9,000/yr` 24/7 cap) via scheduled non-prod scale-down. |
| **2-Region Production (Current Baseline)** | `$2,206` | **`$26,472 / year`** | Baseline hybrid On-Demand + Spot + Warm Standby (`docs/finops-report.md`). |
| **2-Region Production (1-Yr Savings Plan + RI)** | `~$1,540 – $1,765` | **`$18,500 – $21,200 / year`** | Apply 1-Year No-Upfront Compute Savings Plans + Aurora `db.r6g.large` RIs post-stabilization (~20–30% reduction). |

---

## 6. Mandatory FinOps Tagging & Budget Guardrails

### 6.1 Mandatory Cost-Allocation Tagging Schema

All Terraform environments (`dev`, `staging`, `production`, `mumbai`, `sydney`) and platform bootstrap stacks (`backend-bootstrap`, `phase1-test-bucket`) enforce mandatory tagging via `provider "aws" { default_tags { ... } }` and module `tags` variables:

| Tag Key | Canonical Value / Format | Enforcement Source | Status in Repo |
| :--- | :--- | :--- | :--- |
| **`Project`** | `MultiRegionIDP` | `default_tags` in all 5 `infrastructure/environments/*` + `platform/terraform/*` | **Enforced in Terraform** *(replaces legacy `atlas-idp` string in `docs/finops-report.md`)* |
| **`Environment`** | `dev` \| `staging` \| `production` \| `primary` \| `dr` | `default_tags` (`var.environment` / fixed per env stack) | **Enforced in Terraform** |
| **`Team`** | `platform-engineering` \| `mlops` \| `sre-reliability` *(any Backstage `Group`)* | `default_tags` (`var.team`) + [deployment.yaml](applications/mlops-service/k8s/deployment.yaml) | **Enforced in Terraform** |
| **`Service`** | `idp-core` \| `mlops-inference-api` \| `mlops-service` | `default_tags` (`var.service`) + K8s `app` label | **Enforced in Terraform** |
| **`Region`** | `ap-south-1` \| `ap-southeast-2` | `default_tags` (`var.aws_region` / `primary_region` / `dr_region`) + Kustomize `atlasidp.io/region` | **Enforced in Terraform & GitOps** |
| **`Owner`** | `platform-sre@atlasidp.internal` \| `mlops@atlasidp.internal` | `default_tags` (`var.owner`) + Backstage [catalog-info.yaml](applications/mlops-service/catalog-info.yaml) | **Enforced in Terraform** |
| **`ManagedBy`** | `Terraform` | `default_tags` across all Terraform stacks | **Enforced in Terraform** |
| **`Role`** *(Multi-Region Prod)* | `primary` \| `dr` | `production/main.tf` + `modules/database/main.tf` | **Enforced in Prod & DB Module** |
| **`CostCenter`** *(Recommended)* | `CC-PLAT-001` | `docs/dr-reports/fis-experiments.json` & `docs/finops-report.md` | **Recommended Addition** to Terraform `base_tags` before live finance chargeback |

> **AWS Billing Console Action**: Upon first account provisioning, activate `Project`, `Environment`, `Team`, `Service`, `Region`, `Owner`, and `CostCenter` as **User-Defined Cost Allocation Tags** in AWS Billing and Cost Management (`aws ce update-cost-allocation-tags-status`) and attach AWS Config `required-tags` rule in the `Security` account.

### 6.2 AWS Budgets Alert Thresholds (`50%`, `80%`, `100%`)

#### Environment Budget Caps & Escalation Matrix

| Environment Stack | Monthly Cap (`USD`) | `50%` Warning | `80%` Action Required | `100%` Hard Escalation | Notification Target |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`dev`** (`ap-south-1`) | **`$300`** | `$150` | `$240` (audit idle nodes/NAT) | `$300` (execute `terraform destroy` or scale to `0`) | SNS `${name_prefix}-alerts` + `#atlas-finops` + `alert_email_addresses` |
| **`staging`** (`ap-south-1`) | **`$750`** | `$375` | `$600` (pause non-essential FIS/load runs) | `$750` (halt new staging deployments; teardown test infra) | SNS `${name_prefix}-alerts` + `#atlas-finops` + `alert_email_addresses` |
| **`mumbai`** (`ap-south-1`) | **`$1,500`** | `$750` | `$1,200` (review Spot fallback & NAT egress) | `$1,500` (SRE + FinOps Lead review) | SNS `${name_prefix}-alerts` + `#atlas-finops` |
| **`sydney`** (`ap-southeast-2`) | **`$750`** | `$375` | `$600` (verify DR remains scaled down) | `$750` (audit unexpected DR scale-up) | SNS `${name_prefix}-alerts` (when enabled) |
| **`production`** (Dual-Region) | **`$2,200`** | `$1,100` | `$1,760` (FinOps anomaly triage) | `$2,200` (Executive / VP Eng + FinOps review; do NOT auto-kill prod) | SNS `${name_prefix}-alerts` + `#atlas-finops` + `alert_email_addresses` |

#### Terraform Implementation Audit Note (`infrastructure/modules/monitoring/main.tf`)

Inspecting `aws_budgets_budget.monthly` (`infrastructure/modules/monitoring/main.tf`, lines `202–249`) confirms:
- Currently implemented: **`80%` (`ACTUAL`)**, **`100%` (`ACTUAL`)**, and **`100%` (`FORECASTED`)** notifications routed to SNS `${var.name_prefix}-alerts` and `var.alert_email_addresses` (filtered by `TagKeyValue = "Project$${var.budget_project_tag}"` when `var.budget_project_tag` is set).
- **Pre-Provisioning Action Item**: Add a **`50%` (`ACTUAL` / `FORECASTED`)** `notification` block inside `aws_budgets_budget.monthly` (and set `budget_project_tag = "MultiRegionIDP"` in environment callers) before applying any paid AWS environment so all three governance thresholds (`50%`, `80%`, `100%`) fire natively.

---

## 7. Idle-Resource & Post-Drill Teardown Checklist

**Every paid AWS sandbox or DR drill MUST conclude with this ordered teardown sequence** to avoid orphaned NAT Gateways (`~$33/mo` each), unattached EBS volumes, orphaned ALBs, or lingering RDS snapshots.

### 7.1 Step-by-Step Cleanup Sequence

1. **Delete Kubernetes LoadBalancers / Ingresses First** *(prevents orphaned ALBs & target groups blocking VPC deletion)*:
   ```bash
   kubectl delete ingress --all -n mlops-serving --ignore-not-found
   kubectl delete svc --all -n mlops-serving --ignore-not-found
   kubectl delete -f gitops/argocd/mlops-application.yaml --ignore-not-found
   ```
2. **Delete Temporary FIS Experiment Templates**:
   ```bash
   FIS_TEMPLATE_ID="$(aws fis list-experiment-templates --region ap-south-1 --query 'experimentTemplates[0].id' --output text)"
   test -n "${FIS_TEMPLATE_ID}" && [ "${FIS_TEMPLATE_ID}" != "None" ] && aws fis delete-experiment-template --id "${FIS_TEMPLATE_ID}" --region ap-south-1
   ```
3. **Disable Deletion Protection on Ephemeral Drill Aurora Clusters** *(only for non-prod/drill stacks)*:
   ```bash
   # Ensure db_deletion_protection=false and db_skip_final_snapshot=true in drill tfvars before destroy
   ```
4. **Destroy Terraform Infrastructure Stacks in Reverse Dependency Order**:
   ```bash
   # For standalone multi-region deployment:
   terraform -chdir=infrastructure/environments/sydney destroy -auto-approve
   terraform -chdir=infrastructure/environments/mumbai destroy -auto-approve

   # OR for unified production/dev/staging stack:
   terraform -chdir=infrastructure/environments/dev destroy -auto-approve
   terraform -chdir=infrastructure/environments/staging destroy -auto-approve
   terraform -chdir=infrastructure/environments/production destroy -auto-approve
   ```
5. **Tear Down Phase 1 Validation Bucket & Optional Bootstrap State** *(only when retiring the entire sandbox account)*:
   ```bash
   terraform -chdir=platform/terraform/phase1-test-bucket destroy -auto-approve
   # Note: platform/terraform/backend-bootstrap sets prevent_destroy = true on the state S3 bucket;
   # empty bucket versions and remove lifecycle guard only for full account decommissioning.
   ```

### 7.2 Zero-Orphan Post-Teardown Audit Commands

Run immediately after `terraform destroy` across both `ap-south-1` and `ap-southeast-2` to confirm monthly run-rate returns to **`$0.00`**:

```bash
for r in ap-south-1 ap-southeast-2; do
  echo "=== Auditing $r ==="
  aws eks list-clusters --region "$r" --output text
  aws rds describe-db-clusters --region "$r" --query 'DBClusters[*].DBClusterIdentifier' --output text
  aws ec2 describe-nat-gateways --region "$r" --filter Name=state,Values=available --query 'NatGateways[*].NatGatewayId' --output text
  aws ec2 describe-addresses --region "$r" --query 'Addresses[?AssociationId==null].AllocationId' --output text
  aws ec2 describe-volumes --region "$r" --filter Name=status,Values=available --query 'Volumes[*].VolumeId' --output text
  aws elbv2 describe-load-balancers --region "$r" --query 'LoadBalancers[*].LoadBalancerArn' --output text
  aws resourcegroupstaggingapi get-resources --region "$r" --tag-filters Key=Project,Values=MultiRegionIDP --query 'ResourceTagMappingList[*].ResourceARN' --output text
done
```

- [ ] Zero active `eks` clusters returned in `ap-south-1` & `ap-southeast-2`.
- [ ] Zero `available` NAT Gateways, unassociated Elastic IPs, unattached EBS volumes, or ALBs remaining.
- [ ] Zero `Project=MultiRegionIDP` resources remaining via `resourcegroupstaggingapi`.
- [ ] Local Kind & Compose verification cleaned up when idle (`kind delete cluster --name atlasidp-local` and `docker compose down -v` when ending local session).
