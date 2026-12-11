# AtlasIDP — Comprehensive Engineering Gap Analysis

> **Audit Date**: `2026-12-10`  
> **Audited Baseline**: `HEAD` (`8f6cf02`) on `dhinak0210-pixel/multi-region-internal-developer-platform`  
> **Orchestrator Role**: Agent 1 (Principal Architect) executing sequential specialist audits (Agents 2–8) across Landing Zone/Security, Terraform/Multi-Region DR, Self-Service Platform, and QA  
> **Policy**: Zero fabricated verifications; every finding below was directly observed in repository files, CLI checks, and live AWS checks (`Account 319698060219`).

---

## 1. Executive Summary & Live AWS Reality

AtlasIDP currently provides a **working local & serverless vertical slice** (FastAPI MLOps service, Backstage-compatible portal UI/API, Docker image, Kind/Kyverno/Argo Rollouts verification, Prometheus/Grafana configs, 7 regional workload Terraform modules, CI/CD workflows, live GitHub Pages showcase, live Vercel deployment, and an Always-Free AWS Lambda public endpoint in `ap-southeast-2`), plus verified Scope A S3/DynamoDB backend bootstrap in `ap-southeast-2`.

However, **three major enterprise gaps** remain before full Landing Zone governance, live multi-region DR evidence, and Terraform-backed self-service provisioning are complete:

| Area | Current Status | Primary Deficit |
| :--- | :--- | :--- |
| **Gap 1 — AWS Landing Zone & Governance** | Static SCP JSON drafts & docs only | Missing all `8` requested Landing Zone Terraform modules (`organizations`, `organizational-units`, `service-control-policies`, `cloudtrail`, `guardduty`, `security-hub`, `centralized-logging`, `account-security`), missing `docs/security/landing-zone-validation.md`, incomplete SCP protections, Checkov gaps on `platform/terraform/*` |
| **Gap 2 — Live Multi-Region AWS & DR** | Dry-run DR script & placeholder configs | Wrong legacy regions (`us-east-1`/`us-west-2`) in ADRs/runbooks/drill report, fake `123456789012` / `00000000` / `.internal` placeholders in `fis-experiments.json`, `dr-failover.sh`, `mlops-application.yaml`, Kustomize & `staging`; container port/probe bug in `mlops-rollout.yaml`; missing `scripts/teardown.sh`, `aws_fis_experiment_template` IaC, bounded multi-region staging DR, and `docs/dr-reports/live-dr-evidence.md` |
| **Gap 3 — Self-Service Terraform Integration** | App/K8s/Helm scaffolding only | `template.yaml`, `skeleton/`, and `/api/scaffold` cannot request/provision S3, ECR, or least-privilege IAM roles; no `terraform/` directory inside generated services; hardcoded `123456789012` registry in skeleton manifests |

### Live AWS Account Constraints Observed (`next-big-thing`)

Direct inspection via `aws sts get-caller-identity --profile next-big-thing` and read-only AWS API calls on `2026-12-10` established:

1. **Existing Organization Membership**: Account `319698060219` (`AccountFullAccessRole`) is already a **member account** of AWS Organization `o-ztyi3a32qf` (`MasterAccountId: 896329383775`), **not** the Organization management account. It cannot create a new Organization or attach SCPs at Root (`MasterAccountId` required).
2. **Active Restrictive SCP (`p-1gyd30e0`)**: Organization SCP `arn:aws:organizations::896329383775:policy/o-ztyi3a32qf/service_control_policy/p-1gyd30e0` **explicitly denies `ap-south-1`** (`ec2:DescribeVpcs`, `kms:ListKeys` rejected) while permitting **`ap-southeast-2`** (`S3`, `DynamoDB`, `KMS`, `EC2`, `Lambda`, `IAM`, `Logs`, `CloudFront`, `API Gateway V2`).
3. **Missing Account-Level S3 Block**: `aws s3control get-public-access-block --account-id 319698060219` returned `NoSuchPublicAccessBlockConfiguration` (not yet enabled at account level).
4. **Zero-Spend Budget Guards**: Account currently has `ag-news-classifier-prod-monthly-zero-spend-guard` (`$1.00 USD`) and `atlasidp-monthly-budget` (`$2.00 USD`), both at `0.0 USD` actual spend.

---

## 2. Detailed Repository Audit Findings

### 2.1 Existing Implementation (Preserve & Build Upon)

- **Application & Portal Vertical Slice**:
  - `applications/mlops-service/app/{main.py,health.py,model.py}`: FastAPI inference API exposing `/health`, `/ready`, `/predict`, `/metrics` on port `8000`.
  - `platform/backstage/portal/server.py`, `main.py`, `lambda_handler.py`: Unified self-service portal (`/`), catalog (`/api/catalog`), skeleton renderer (`/api/scaffold`), Swagger (`/docs`), and live Lambda/Vercel endpoints.
  - `platform/templates/mlops-service/{template.yaml,skeleton/}`: Renders `18` files (`app/`, `tests/`, `Dockerfile`, `.dockerignore`, `requirements.txt`, `pyproject.toml`, `helm/mlops/`, `k8s/`, `dashboards/service.json`, `.github/workflows/deploy.yml`, `catalog-info.yaml`).
- **Regional Workload Terraform Modules** (`infrastructure/modules/`):
  - `vpc`, `eks`, `ecr`, `s3-replication`, `database`, `iam`, `monitoring` exist with `main.tf`, `variables.tf`, and `outputs.tf` (no `versions.tf`, `README.md`, or `examples/`).
  - `infrastructure/modules/database/main.tf` implements KMS-encrypted Aurora PostgreSQL Global Cluster (`is_primary`, `enable_global_cluster`, `enable_global_write_forwarding`).
  - `infrastructure/modules/monitoring/main.tf` implements KMS-encrypted SNS/Logs, Aurora alarms, AWS Budgets, and conditional Route 53 health checks & failover records (`enable_route53_failover`).
- **Bootstrap & Always-Free AWS Stacks** (`platform/terraform/`):
  - `backend-bootstrap` (`ap-southeast-2` S3 state bucket + DynamoDB lock + KMS CMK applied in `319698060219`), `phase1-test-bucket` (applied, tested, and destroyed), and `aws-free-lambda-portal` (live `lambda-url.ap-southeast-2.on.aws`).
- **Governance, Observability & GitOps**:
  - `security/kyverno/`: `5` `ValidatingPolicy` manifests + compliant/non-compliant examples (`non-compliant-test-pod.yaml`, `compliant-test-pod.yaml`).
  - `security/checkov/.checkov.yaml`: `16` hard-fail checks enforced over `infrastructure/`.
  - `observability/`: Prometheus values, OTel collector config, multi-window burn-rate `PrometheusRule`, Grafana SLO dashboard JSON.
  - `gitops/`: Argo CD `ApplicationSet` (`mlops-application.yaml`), `mumbai`/`sydney` Kustomize overlays, and Argo Rollouts canary + `AnalysisTemplate`.

---

### 2.2 Gap 1 Audit — AWS Landing Zone & Governance

| Check Item | Audit Finding | Severity |
| :--- | :--- | :--- |
| **Required Landing Zone Modules** | **0 of 8 exist**: `infrastructure/modules/` lacks `organizations/`, `organizational-units/`, `service-control-policies/`, `cloudtrail/`, `guardduty/`, `security-hub/`, `centralized-logging/`, and `account-security/`. | **High** |
| **Module Documentation & Standards** | All `7` existing modules (`vpc`, `eks`, `ecr`, `s3-replication`, `database`, `iam`, `monitoring`) lack `versions.tf`, `README.md`, and `examples/`. | **Medium** |
| **SCP Region Lockdown** | `security/scp/deny-unauthorized-regions.json` exists only as standalone JSON (not deployed/attached via Terraform) and exempts only `OrganizationAccountAccessRole` & `AtlasIDP-BreakGlassAdmin` (`deny-unauthorized-regions.json:36-39`) without configurable admin roles or Security Hub global endpoint handling. | **Medium** |
| **SCP Public S3 Bug** | `security/scp/deny-public-s3-and-unencrypted.json:8-19` blocks `s3:PutBucketPublicAccessBlock` for everyone except `AtlasIDP-BreakGlassAdmin`. Non-breakglass Terraform CI roles calling `aws_s3_bucket_public_access_block` to **enable** protection will be denied. Also `DenyUnencryptedS3PutObject` (`lines 41-49`) breaks uploads relying on default bucket KMS encryption unless clients pass `x-amz-server-side-encryption`. | **High** |
| **Missing Security Service Protection SCP** | No SCP currently blocks disabling CloudTrail (`StopLogging`/`DeleteTrail`), GuardDuty (`DeleteDetector`/`DisassociateMembers`), Security Hub (`DisableSecurityHub`), AWS Config (`StopConfigurationRecorder`), or EBS default encryption. | **High** |
| **Missing Validation Guide** | `docs/security/landing-zone-validation.md` does not exist (`docs/security/` directory absent). | **Medium** |
| **Terraform Lint / CI Scope** | `tflint` is missing locally; `.github/workflows/terraform-pr.yml` scans only `infrastructure/` with Checkov (`platform/terraform/*` is excluded from Checkov), and `terraform-validate` matrix omits `platform/terraform/aws-free-lambda-portal` and any new Landing Zone modules. `upload-sarif` uses `continue-on-error: true`. | **Medium** |

---

### 2.3 Gap 2 Audit — Live Multi-Region AWS Deployment, Staging, FIS & DR

#### A. Placeholder Values & Invalid Identifiers Found

| File & Lines | Observed Placeholder / Invalid Value | Required Fix |
| :--- | :--- | :--- |
| `docs/dr-reports/fis-experiments.json:6,13,23,54,57` | Hardcoded `123456789012`, fake nodegroup UUID `00000000-0000-0000-0000-000000000000`, static single template (`ap-south-1` only) | Convert to parameterized template(s) / Terraform `aws_fis_experiment_template` across all 5 chaos scenarios populated from Terraform outputs; never invent resource IDs |
| `gitops/argocd/mlops-application.yaml:18,25` | Placeholder cluster endpoints `https://eks-mumbai.atlasidp.internal`, `https://eks-sydney.atlasidp.internal` | Parameterize/document as cluster registration targets replaced from Terraform/Argo CD cluster secrets, add `staging` support, align port/namespace consistency |
| `gitops/rollouts/mlops-rollout.yaml:21,34,38,41,54,60` | **Runtime Bug**: `containerPort: 8080`, probes `/healthz/live` & `/healthz/ready`, `prometheus.io/port: "8080"`, placeholder image `ghcr.io/atlasidp/mlops-inference-api:v1.4.2`, bucket `atlasidp-ml-artifacts-prod` | Fix port `8000` & probes `/health` & `/ready` to match `applications/mlops-service/app/health.py` (`8000`), align bucket naming per environment |
| `gitops/clusters/mumbai/kustomization.yaml:19,31` & `sydney/kustomization.yaml:19,31` | Hardcoded `123456789012.dkr.ecr.*.amazonaws.com/...` and bucket names omitting account-ID suffix | Wire workflow/parameterization cleanly; align S3 bucket names with Terraform outputs |
| `docs/dr-reports/dr-failover.sh:27,42-48` | Fallbacks `ACCOUNT_ID=123456789012`, `HOSTED_ZONE_ID=Z0123456789ATLASIDP`, `HEALTH_CHECK_ID=hc-ap-south-1-atlasidp-alb`, `DR_ALB_DNS=dualstack.atlasidp-sydney-alb-123456789...`, `.internal` domains | Auto-resolve caller account ID via STS / Terraform outputs cleanly and fail explicitly on missing real resource IDs in non-dry-run mode |
| `docs/dr-reports/dr-drill-report.md:6-7,38-39` | `YYYY-MM-DD`, `<Name>`, `RTO = TBD`, `RPO = TBD`, unchecked `[ ]` checklist | Reconcile to `ap-south-1` / `ap-southeast-2`, add explicit `NOT EXECUTED / BLOCKED` vs executed status tables matching `60m` RTO / `15m` RPO targets |
| `infrastructure/environments/*/variables.tf` & `*.tfvars.example` | `"atlasidp/atlasidp"`, `"platform-gitops"`, `"platform-sre@example.com"`, `"idp.example.com"`, `123456789012:key/example-key-id`, `platform-sre@atlasidp.internal` | Default `github_repositories` cleanly to `dhinak0210-pixel/multi-region-internal-developer-platform` or explicit `var`, clarify placeholder/custom domain examples |

#### B. Incorrect Regional References (`us-east-1` / `us-west-2` Drift)

Multiple core design and operations docs still describe `us-east-1` / `us-west-2` instead of AtlasIDP's canonical `ap-south-1` (Mumbai) -> `ap-southeast-2` (Sydney) architecture:
- `docs/adr/002-active-passive-multi-region.md:1,8-9,12,16-17,22` (`us-east-1` / `us-west-2`, `15m` RTO / `1m` RPO)
- `docs/adr/001-terraform-over-crossplane.md:7` (`us-east-1` and `us-west-2`)
- `docs/dr-reports/dr-drill-report.md:8-9,14,16,20,22,26-27,30-33` (`us-east-1` / `us-west-2`, `idp.atlas.internal`, `atlas-idp-aurora-usw2`)
- `docs/runbooks/region-failure.md:4,9-11,22,26-27,31-48` (`us-east-1` / `us-west-2`, `atlas-idp-prod-usw2`, `<ACCOUNT_ID>`, `<primary-hc-id>`)
- `docs/runbooks/eks-failure.md:16,22,37,49,58-59` (`us-east-1`, `us-west-2`, `atlas-idp-prod-use1`)
- `docs/runbooks/database-failure.md:5,7,21-22,25,36,45` (`us-east-1`, `us-west-2`, `atlas-idp-aurora-use1`)
- `docs/runbooks/security-incident.md:21` (`us-east-1` GuardDuty check)

#### C. Staging, Route 53, FIS, Teardown & Live Evidence Gaps

- **Staging Stack (`infrastructure/environments/staging/`)**: Single-region (`ap-south-1`) only (`main.tf:16-134`), `enable_global_cluster = false`, `enable_route53_failover = false`, and defaults to `$750/mo` sizing (`t3.large`, `db.r6g.large`) rather than a bounded minimal multi-region DR staging topology.
- **AWS FIS IaC**: Zero `aws_fis_experiment_template` resources or FIS IAM execution role exist in `infrastructure/` (`modules/` or `environments/`); only 1 static JSON template (`fis-experiments.json`) covering pod delete + node termination exists.
- **Teardown Safety Script (`scripts/teardown.sh`)**: `scripts/` directory does **not exist**. No environment-validated, confirmation-gated, shared/mgmt/security-protected `terraform destroy` plan-review script exists.
- **Live DR Evidence (`docs/dr-reports/live-dr-evidence.md`)**: Missing. Live AWS DR execution has **not been performed** yet (account `319698060219` is also blocked in `ap-south-1` by SCP `p-1gyd30e0` and paid EKS/Aurora deployment requires explicit owner budget approval).

---

### 2.4 Gap 3 Audit — Self-Service Terraform Integration & QA

- **Backstage Template (`platform/templates/mlops-service/template.yaml`)**:
  - Has parameters for service metadata, compute limits, deployment strategy, and `repoUrl` (`lines 16-74`), **missing** optional infrastructure request flags and parameters for:
    1. S3 bucket provisioning (`enable_s3_bucket`, versioning/retention config)
    2. ECR repository provisioning (`enable_ecr_repository`, scan-on-push/tag immutability)
    3. IAM service role / IRSA provisioning (`enable_iam_role`, least-privilege scoped access selector — explicitly blocking custom/arbitrary privileged `*` policies).
- **Portal Form & FastAPI Scaffolder (`platform/backstage/portal/server.py` & `main.py`)**:
  - `/api/scaffold` (`server.py:139-227`) accepts only service/team/env/region/app-type/CPU/mem/strategy/`init_git`. Does not accept, validate, enforce least-privilege IAM constraints on, or render optional infrastructure inputs.
  - UI form (`server.py:276-320`) lacks infrastructure checkboxes/policy selectors.
- **Generated Service Skeleton (`platform/templates/mlops-service/skeleton/`)**:
  - Contains `k8s/` (not `kubernetes/`), **lacks `terraform/`** directory (`main.tf`, `variables.tf`, `outputs.tf`, `versions.tf`, `backend.tf`, `terraform.tfvars.example`), hardcodes `123456789012.dkr.ecr...` in `helm/mlops/values.yaml:4` and `k8s/deployment.yaml:50`, and `skeleton/.github/workflows/deploy.yml` has no conditional Terraform `fmt` / `validate` / `checkov` / `plan` steps for requested service infrastructure.
- **Testing & CI Coverage (`tests/`, `.github/workflows/`)**:
  - `pytest` runs `7` tests total (`4` MLOps unit tests + `3` unified portal tests). Missing: automated validation of generated skeleton variants (S3/ECR/IAM combinations + rejection of privileged IAM requests), Terraform module validation/plan tests across Landing Zone + staging + service modules, Checkov compliance across `platform/terraform/*`, and `scripts/teardown.sh` safety checks (`syntax`, protection guards).

---

## 3. Required Remediation Plan & Sequencing

1. **Gap 1 (Zero-Cost Local IaC + Validation Docs — Safe to build & validate locally right away)**:
   - Implement all `8` reusable modules under `infrastructure/modules/` (`organizations`, `organizational-units`, `service-control-policies`, `cloudtrail`, `guardduty`, `security-hub`, `centralized-logging`, `account-security`) with `main.tf`, `variables.tf`, `outputs.tf`, `versions.tf`, `README.md`, and `examples/`.
   - Add `versions.tf` + `README.md` across the `7` existing workload modules (`vpc`, `eks`, `ecr`, `s3-replication`, `database`, `iam`, `monitoring`) for uniform module quality.
   - Fix SCP JSON guardrails (allow non-breakglass CI/Terraform roles to enable Public Access Block while denying disabling/deleting it; enforce KMS/TLS safely without breaking bucket-default KMS encryption; add SCP protecting CloudTrail, GuardDuty, Security Hub, Config, and EBS encryption; parameterize exempt admin roles).
   - Author `docs/security/landing-zone-validation.md` with AWS Organizations / OU / SCP / CloudTrail / GuardDuty / Security Hub read-only verification commands and note live AWS `319698060219` Organization reality (`o-ztyi3a32qf`, SCP `p-1gyd30e0` blocker in `ap-south-1`).

2. **Gap 2 (Zero-Cost Code/IaC/DR Alignment + Explicit Gate on Paid AWS Staging)**:
   - Reconcile all legacy `us-east-1`/`us-west-2` references (`001`, `002`, `dr-drill-report.md`, `docs/runbooks/*.md`) to `ap-south-1` / `ap-southeast-2`.
   - Fix the port/probe bug (`8080` / `/healthz/*` -> `8000` / `/health`, `/ready`) in `gitops/rollouts/mlops-rollout.yaml` and replace fake placeholders across `fis-experiments.json`, `mlops-application.yaml`, `dr-failover.sh`, `kustomization.yaml`, and `environments/*`.
   - Add reusable `aws_fis_experiment_template` + FIS IAM role IaC covering the controlled chaos scenarios with CloudWatch stop conditions, and build a bounded `staging` multi-region/DR configuration + `scripts/teardown.sh` with strict environment/account/approval safety checks.
   - Author `docs/dr-reports/live-dr-evidence.md` clearly separating locally executed checks from AWS-live items marked **`NOT EXECUTED / BLOCKED`** until paid AWS deployment is approved & SCP `p-1gyd30e0` allows `ap-south-1`.

3. **Gap 3 (Self-Service Terraform Integration & Automated QA)**:
   - Extend `platform/templates/mlops-service/template.yaml`, `skeleton/` (adding `terraform/` module calls/resources + `kubernetes/` symlink or directory alignment + `deploy.yml` Terraform validation/plan job), and `platform/backstage/portal/server.py` (`/api/scaffold` + HTML form + strict IAM policy allowlist validation).
   - Expand `tests/` and `.github/workflows/` (`terraform-pr.yml` matrix covering all modules, automated template-with-Terraform rendering/validation tests, `teardown.sh` guard tests).

---

## 4. External Blockers for Live AWS Execution (Cannot Be Bypassed)

1. **AWS Organizations Root/Management Access**: Account `319698060219` is a **member account** of existing Organization `o-ztyi3a32qf` (`MasterAccountId: 896329383775`). Applying `organizations`, `organizational-units`, or attaching SCPs requires credentials in management account `896329383775` (never attempt to overwrite an existing organization without explicit owner approval).
2. **`ap-south-1` Region SCP Block (`p-1gyd30e0`)**: Primary region `ap-south-1` is currently denied on `319698060219` by SCP `p-1gyd30e0`. Multi-region AWS staging (`ap-south-1` + `ap-southeast-2`) requires an Organization-level SCP update allowing `ap-south-1`.
3. **Paid Cloud Spend Approval**: Live multi-region staging/DR infrastructure (EKS clusters, EC2 nodes, NAT Gateways, Aurora Global DB, ALB, Route 53) exceeds AWS Free Tier (`~$320–$480/mo` 24/7 or `~$2.30–$2.78` per 4-hour ephemeral drill) and requires explicit budget approval before `terraform apply` or AWS FIS execution.

---

## 5. Gap Closure Verification Ledger (Post-Remediation)

| Gap Area | Implemented Artifacts | Local / CI Static Verification | Live AWS Execution Status |
| :--- | :--- | :--- | :--- |
| **Gap 1 — Landing Zone & Governance** | Added `8` Terraform modules (`organizations`, `organizational-units`, `service-control-policies`, `centralized-logging`, `cloudtrail`, `guardduty`, `security-hub`, `account-security`), added `versions.tf` + `README.md` across existing `7` modules, hardened `security/scp/*.json`, added `docs/security/landing-zone-validation.md`. | **VERIFIED LOCALLY**: `jq` JSON valid (`3/3`), `terraform fmt -check` clean, `terraform validate` passed across all modules & examples, Checkov hard-fail green (`0` critical/high Trivy findings). | **NOT EXECUTED / BLOCKED**: Account `319698060219` is a member of `o-ztyi3a32qf` (`MasterAccountId: 896329383775`) and cannot create Organizations or modify parent SCP `p-1gyd30e0` without management account approval. |
| **Gap 2 — Multi-Region Staging, FIS, Teardown & DR** | Upgraded `infrastructure/environments/staging/` to bounded `ap-south-1` + `ap-southeast-2` topology (`t3.medium`, Aurora Global DB, S3/ECR CRR, Route 53 toggle, FIS), added `infrastructure/modules/fis/`, parameterized `fis-experiments.json`, added `fis-experiment-prerequisites.md`, `fis-execution-guide.md`, `game-day-results.md`, `live-dr-evidence.md`, created guarded `scripts/teardown.sh`, fixed `mlops-rollout.yaml` (`8000`, `/health`, `/ready`), removed `123456789012` / legacy `us-east-1`/`us-west-2` drift across ADRs & runbooks. | **VERIFIED LOCALLY**: `terraform validate` passed across all `5` environments, `checkov -d infrastructure` passed (`881` passed, `16/16` hard-fail green, exit `0`), `helm lint` (`0` fails), `kubectl kustomize` (`mumbai`/`sydney`), `teardown.sh` & `dr-failover.sh --dry-run` safety tests passed (`pytest 35/35`). | **NOT EXECUTED / BLOCKED**: Live staging EKS/Aurora/FIS drills not run because parent SCP `p-1gyd30e0` blocks `ap-south-1` on `319698060219` and paid staging compute requires explicit owner budget approval. |
| **Gap 3 — Self-Service Terraform Provisioning & QA** | Extended `template.yaml`, `skeleton/` (`terraform/` conditional templates, `README.md`, `deploy.yml` Terraform validation job), `/api/scaffold`, `/api/scaffold/download/{service}.zip`, portal UI, `tests/test_scaffold_terraform.py`, `tests/test_scripts_and_policies.py`, and `.github/workflows/terraform-pr.yml`. | **VERIFIED LOCALLY**: `pytest 35/35` passed (app-only, S3, ECR, 3 IAM profiles, all-enabled ZIP + `terraform validate`, invalid/admin policy rejections), `ruff` `0` errors, Lambda container smoke test passed (`4.10 MiB` bundle). | **N/A (Plan-Only Design)**: Portal strictly separates generation from execution (`terraform apply` never auto-invoked on scaffold). |
