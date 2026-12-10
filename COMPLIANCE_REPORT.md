# Security & Compliance Report — AtlasIDP

> **Audit Date**: 2026-12-09  
> **Audit Scope**: Static IaC (`Checkov`, `Trivy`), Kubernetes Pod Security Standards (`restricted`) & Kyverno policies, AWS Organizations SCPs, AWS Config / Security Hub / GuardDuty posture, and GitHub Branch Protection / OIDC controls.  
> **Status Legend**:
> - **PASS**: Verified compliant in current repository code/manifests by direct inspection or live local scan.
> - **FAIL (Code Gap)**: Verified non-compliant in current repository files by live scan; code remediation specified below.
> - **PENDING LOCAL CLUSTER**: Policy/manifest authored; runtime enforcement awaiting Kyverno installation on `kind-atlasidp-local`.
> - **PENDING LIVE AWS DEPLOYMENT**: Cloud-only control requiring authenticated AWS Organizations/account deployment (Phase 9+, blocked by active zero-cost policy and unauthenticated AWS CLI).
> - **PENDING GITHUB REMOTE CONFIGURATION**: Repository-level GitHub rule/setting awaiting `origin` remote push.

---

## Executive Compliance Summary

| Compliance Domain | Source Artifacts | Local Verification Method | Current Compliance Posture |
| :--- | :--- | :--- | :--- |
| **Checkov Terraform IaC Gate** | [security/checkov/.checkov.yaml](security/checkov/.checkov.yaml), [infrastructure/](infrastructure/) | Executed `checkov 3.4.14` (`690` passed, `43` failed, `0` skipped across `239` resources; **Exit Code `0`**) | **PASS (Hard-Fail Gate Green — 13/13 `hard-fail-on` rules PASS; `43` advisory/non-hard-fail items remaining)** |
| **Trivy Misconfig & Secret Scan** | Entire repository (`.`) | Executed `trivy fs --scanners misconfig,secret --severity CRITICAL,HIGH .` | **0 Terraform misconfigs, 0 Secrets found**; `1` HIGH K8s gap (`KSV-0014` in `applications/mlops-service/k8s/deployment.yaml`) + `3` intentional in `non-compliant-test-pod.yaml` |
| **Kyverno & Pod Security (`restricted`)** | [security/kyverno/](security/kyverno/), [gitops/clusters/](gitops/clusters/) | Manifest inspection + Trivy K8s scan | **5/5 ClusterPolicies & PSA `restricted` authored**; `KSV-0014` gap in local `k8s/deployment.yaml`; **Live cluster test PENDING LOCAL CLUSTER** |
| **AWS Organizations SCPs** | [security/scp/](security/scp/) | JSON policy & condition audit | **2/2 SCPs authored & valid**; OU attachment **PENDING LIVE AWS DEPLOYMENT** |
| **AWS Config / Security Hub / GuardDuty** | [docs/threat-model/stride.md](docs/threat-model/stride.md), [docs/runbooks/security-incident.md](docs/runbooks/security-incident.md) | Control mapping against Terraform & runbooks | **PENDING LIVE AWS DEPLOYMENT** (all cloud detectors/aggregators reside in `Security` account) |
| **GitHub OIDC & Branch Protection** | [infrastructure/modules/iam/main.tf](infrastructure/modules/iam/main.tf), [.github/workflows/](.github/workflows/) | Workflow & IAM trust policy inspection | **OIDC/CI workflows authored** (`pull_request` `sub` hardening recommended); remote rulesets **PENDING GITHUB REMOTE CONFIGURATION** |

---

## 1. Checkov Terraform Compliance Mapping

### 1.1 Live Checkov Scan Execution Summary

- **Command**: `checkov --config-file security/checkov/.checkov.yaml -d infrastructure --output cli`
- **Tool Version**: `checkov 3.4.14`
- **Scan Scope**: `239` evaluated Terraform resources across `infrastructure/environments/{dev,staging,production,mumbai,sydney}` and `infrastructure/modules/*`
- **Observed Totals**: **`690 Passed`**, **`43 Failed`**, **`0 Skipped`**, **Exit Code: `0`** (all 13 `hard-fail-on` rules pass).

### 1.2 Hard-Fail & Skipped Policy Rules (`security/checkov/.checkov.yaml`)

| Checkov ID | Configured Role in `.checkov.yaml` | Actual Checkov 3.4.14 Rule Description | Observed Status | Evaluated Scope / Implementation Details | Notes & Recommendations |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`CKV_AWS_19`** | `hard-fail-on` | Ensure all data stored in the S3 bucket is securely encrypted at rest | **PASS** | `s3-replication` configures `aws_s3_bucket_server_side_encryption_configuration` (`aws:kms`). | Compliant. |
| **`CKV_AWS_20`** | `hard-fail-on` | S3 bucket has an ACL defined which allows READ access to everyone | **PASS** | No public S3 ACLs configured anywhere in `infrastructure/`. | Compliant. |
| **`CKV_AWS_21`** | `hard-fail-on` | Ensure all data stored in the S3 bucket have versioning enabled | **PASS** | `aws_s3_bucket_versioning` (`status = "Enabled"`) in `modules/s3-replication/main.tf`. | Compliant. |
| **`CKV_AWS_53`** | `hard-fail-on` | Ensure S3 bucket has block public ACLs enabled | **PASS** | `block_public_acls = true` in `modules/s3-replication/main.tf`. | Compliant. |
| **`CKV_AWS_54`** | `hard-fail-on` | Ensure S3 bucket has block public policy enabled | **PASS** | `block_public_policy = true` in `modules/s3-replication/main.tf`. | Compliant. |
| **`CKV_AWS_55`** | `hard-fail-on` | Ensure S3 bucket has ignore public ACLs enabled | **PASS** | `ignore_public_acls = true` in `modules/s3-replication/main.tf`. | Compliant. |
| **`CKV_AWS_56`** | `hard-fail-on` | Ensure S3 bucket has `restrict_public_buckets` enabled | **PASS** | `restrict_public_buckets = true` in `modules/s3-replication/main.tf`. | Compliant. |
| **`CKV_AWS_145`** | `hard-fail-on` | Ensure that S3 buckets are encrypted with KMS by default | **PASS** | `kms_master_key_id = aws_kms_key.s3.arn`, `sse_algorithm = "aws:kms"`. | Compliant. |
| **`CKV_AWS_38`** | `hard-fail-on` *(commented as EKS secrets encryption)* | Ensure AWS EKS public access CIDRs are restricted (not `0.0.0.0/0`) | **PASS** | All 5 environment stacks default `eks_endpoint_public_access = false`. | Set `default = false` directly in `modules/eks/variables.tf` and update `.checkov.yaml` comments (`CKV_AWS_38` = public CIDRs, `CKV_AWS_58` = secrets encryption). |
| **`CKV_AWS_39`** | `hard-fail-on` | Ensure Amazon EKS public endpoint is disabled | **PASS** | Passed across all environment stacks (`eks_endpoint_public_access = false`). | Compliant. |
| **`CKV_AWS_58`** | `hard-fail-on` *(commented as EKS control plane logging)* | Ensure EKS Cluster has Secrets Encryption Enabled | **PASS** | `aws_eks_cluster.this` in `modules/eks/main.tf` defines `encryption_config { resources = ["secrets"] }` using `aws_kms_key.eks.arn` (Trivy `AWS-0039` also `0` failures). | Control-plane logging (`CKV_AWS_37`) is also enabled via `enabled_cluster_log_types`; add `CKV_AWS_37` explicitly to `hard-fail-on`. |
| **`CKV_AWS_158`** | `hard-fail-on` | Ensure that CloudWatch Log Group is encrypted by KMS | **PASS** | All CloudWatch Log Groups across `eks`, `vpc` (`aws_kms_key.vpc_logs`), `database`, and `monitoring` specify `kms_key_id`. | Compliant. |
| **`CKV_AWS_7`** | `hard-fail-on` | Ensure rotation for customer created CMKs is enabled | **PASS** | `enable_key_rotation = true` present on `eks`, `vpc_logs`, `rds`, `ecr`, `s3`, `monitoring`, `state`, and `phase1` KMS keys. | Compliant. |
| **`CKV_AWS_144`** | `skip-check` | Ensure that S3 bucket has cross-region replication enabled | **SKIPPED (Policy)** | Intentionally suppressed in `.checkov.yaml` because non-primary / DR replica buckets (`sydney`, `dev`, `staging`) do not replicate outward. | Maintain documented suppression in `.checkov.yaml`. |

### 1.3 Remaining Non-Hard-Fail Checkov Findings (`43` Total Advisory Failures)

All `hard-fail-on` checks and all Trivy Terraform misconfiguration checks now pass. The remaining `43` non-hard-fail Checkov findings fall into 10 check IDs:

| Check ID | Count | Affected File / Resource | Description & Recommended Remediation |
| :--- | :--- | :--- | :--- |
| **`CKV_AWS_338`** | `9` | `modules/eks`, `modules/vpc`, `modules/database`, `modules/monitoring` | CloudWatch log groups configure `7`/`14`/`30`/`90` day retention rather than `>= 365` days. Increase production retention to `365` days or archive to S3 Glacier in `Security` account. |
| **`CKV_AWS_109` / `111` / `356`** | `6` each (`18`) | `modules/database/main.tf`, `modules/monitoring/main.tf` | Root account KMS key policy statements (`actions = ["kms:*"]`, `resources = ["*"]`) trigger Checkov's `aws_iam_policy_document` checks (while `jsonencode` key policies in `eks`/`vpc`/`ecr`/`s3` satisfy the same standard pattern). Document IAM KMS scope or suppress with `cloud-security` sign-off. |
| **`CKV_AWS_18`** | `3` | `modules/s3-replication/main.tf` | S3 server access logging (`aws_s3_bucket_logging`) not configured on model artifacts buckets. Add access logging target bucket in production. |
| **`CKV_AWS_394`** | `3` | `modules/vpc/main.tf` (`aws_availability_zones.available`) | Unpinned `aws_availability_zones` data source. Pin explicit AZ lists or zone IDs per region via variables. |
| **`CKV2_AWS_27`** | `3` | `modules/database/main.tf` | PostgreSQL `log_statement` query logging not set in `aws_rds_cluster_parameter_group.this`. Add `log_statement = "ddl"` (and `pgaudit` if needed). |
| **`CKV2_AWS_62`** | `3` | `modules/s3-replication/main.tf` | S3 event notifications (`aws_s3_bucket_notification`) not configured. Enable EventBridge/SNS notifications for model artifact mutations. |
| **`CKV2_AWS_8`** | `3` | `modules/database/main.tf` | Aurora cluster lacks AWS Backup plan (`aws_backup_plan` / `aws_backup_selection`). Attach centralized backup plan for compliance governance. |
| **`CKV_AWS_139`** | `1` | `environments/staging/main.tf` (`module.database`) | `db_deletion_protection` defaults to `false` in `staging` (`true` in `mumbai`, `sydney`, `production`). Enable `true` in `staging`. |

> **Trivy Verification Note**: Live `trivy fs --scanners misconfig,secret --severity CRITICAL,HIGH .` reports **`0` misconfigurations across all Terraform modules/environments** and **`0` hardcoded secrets** across the entire workspace. Only `applications/mlops-service/k8s/deployment.yaml` (`KSV-0014 HIGH`: `readOnlyRootFilesystem: false`) and the intentionally vulnerable test pod `security/kyverno/examples/non-compliant-test-pod.yaml` (`3` HIGH findings) report failures.

---

## 2. Kyverno & Kubernetes Pod Security Standards (`restricted`) Compliance

### 2.1 Pod Security Standards (`restricted`) & Runtime Guardrail Matrix

| PSS `restricted` / Platform Control | Pod Security Admission (PSA) | Kyverno Policy (`security/kyverno/`) | Workload Manifests Status | Status & Gap Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Disallow Privileged Containers** | `pod-security.kubernetes.io/enforce: restricted` (`mumbai`, `sydney` `namespace.yaml`) | `require-non-root-and-no-privileged` (`disallow-privileged-containers`, `Enforce`) | Helm chart, skeleton `deployment.yaml`, `compliant-test-pod.yaml` set `privileged: false`; `non-compliant-test-pod.yaml` intentionally sets `true`. | **PASS (Manifests)** / **PENDING LOCAL CLUSTER** |
| **Privilege Escalation Disallowed** | PSA `restricted` | `require-security-context` (`require-allow-privilege-escalation-false`, `Enforce`) | All prod overlays, Helm, skeleton, and `k8s/deployment.yaml` set `allowPrivilegeEscalation: false`. Base `gitops/rollouts/mlops-rollout.yaml` receives it via Kustomize patch. | **PASS (Manifests)** / **PENDING LOCAL CLUSTER** |
| **Non-Root Execution (`runAsNonRoot: true`)** | PSA `restricted` | `require-non-root-and-no-privileged` (`check-run-as-non-root`, `Enforce`) | Both `Dockerfile`s run as `appuser` (with `apt-get upgrade` OS patching); manifests set `runAsNonRoot: true`, `runAsUser: 1000`. *Note*: `require-non-root.yaml` uses optional `=(securityContext)` pattern — tighten to mandatory `securityContext` or rely jointly on PSA `restricted`. | **PASS (With Hardening Note)** / **PENDING LOCAL CLUSTER** |
| **Drop All Linux Capabilities** | PSA `restricted` (`ALL`) | `require-security-context` (`require-drop-all-capabilities`, `Enforce`) | Helm, skeleton, `k8s/deployment.yaml`, `compliant-test-pod.yaml`, and Mumbai/Sydney Kustomize overlays explicitly set `capabilities.drop: ["ALL"]`. | **PASS (Manifests)** / **PENDING LOCAL CLUSTER** |
| **Seccomp Profile (`RuntimeDefault`)** | PSA `restricted` | `require-security-context` (`require-seccomp-runtime-default`, `Enforce`) | Present in Helm, skeleton, `compliant-test-pod.yaml`, and Mumbai/Sydney overlays. Missing in local `applications/mlops-service/k8s/deployment.yaml` and unpatched `mlops-rollout.yaml`. | **PARTIAL** (`k8s/deployment.yaml` needs `seccompProfile: RuntimeDefault`) |
| **Read-Only Root Filesystem** | Defense-in-depth (`KSV-0014`) | Recommended Kyverno rule addition | Helm, skeleton, `compliant-test-pod.yaml`, and Mumbai/Sydney overlays set `readOnlyRootFilesystem: true`. **`applications/mlops-service/k8s/deployment.yaml` sets `false` (Trivy `KSV-0014 HIGH`).** | **FAIL (Code Gap)** in `applications/mlops-service/k8s/deployment.yaml` |
| **Disable ServiceAccount Token Automount** | Least-privilege identity | Recommended Kyverno rule addition | Helm, skeleton, and `compliant-test-pod.yaml` set `automountServiceAccountToken: false`. Missing in `applications/mlops-service/k8s/deployment.yaml` and `mlops-rollout.yaml`. | **PARTIAL** |
| **CPU & Memory Requests / Limits** | Platform reliability | `require-resource-limits` (`validate-cpu-memory-limits`, `Enforce`) | All Deployments, Rollout, Helm, and skeleton specify CPU & memory `requests` and `limits`. | **PASS (Manifests)** / **PENDING LOCAL CLUSTER** |
| **Namespace ResourceQuota Governance** | Multi-tenancy | `require-namespace-quota` (auto-generates & protects `default-resource-quota`) | `gitops/clusters/{mumbai,sydney}/resource-quota.yaml` and skeleton `k8s/resourcequota.yaml` define `ResourceQuota` + `LimitRange`. | **PASS (Manifests)** / **PENDING LOCAL CLUSTER** |
| **Approved ECR Registry & Immutable Tags** | Supply chain integrity | `restrict-image-registry-and-tag` (`validate-ecr-registry`, `disallow-latest-tag`, `Enforce`) | Mumbai/Sydney Kustomize overlays rewrite image to `123456789012.dkr.ecr.<region>.amazonaws.com/atlasidp/platform:v1.4.2`. *Gap*: `gitops/argocd/mlops-application.yaml` points `path: gitops/rollouts` (which still has `ghcr.io/...`) instead of `gitops/clusters/<cluster>`. | **PARTIAL** (`mlops-application.yaml` path must target cluster overlays) |

> **Local Kind Cluster Status**: On `kind-atlasidp-local` (`Kubernetes v1.31.2`), `kubectl get crd` confirms Kyverno CRDs are **not yet installed**. Gate 7 live admission validation (`compliant-test-pod.yaml` accepted / `non-compliant-test-pod.yaml` rejected) remains **PENDING LOCAL CLUSTER**.

---

## 3. AWS Config, Security Hub, GuardDuty & Organizations SCP Controls

> **IMPORTANT**: All controls in Section 3 are **cloud-only AWS controls** and are **PENDING LIVE AWS DEPLOYMENT**. As verified in [ENVIRONMENT_REPORT.md](ENVIRONMENT_REPORT.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md), the local AWS CLI has no active authenticated session and no cloud accounts/resources have been provisioned under the active Zero-Cost Policy.

### 3.1 AWS Organizations Service Control Policies (SCPs)

| Policy Artifact | Target OUs | Enforced Guardrail | Code Readiness | Cloud Status |
| :--- | :--- | :--- | :--- | :--- |
| [deny-unauthorized-regions.json](security/scp/deny-unauthorized-regions.json) | `Shared Services OU`, `Workloads OU` | Denies regional API calls outside `ap-south-1`, `ap-southeast-2`, `us-east-1` while exempting 17 global services and `OrganizationAccountAccessRole` / `AtlasIDP-BreakGlassAdmin`. | Authored & valid JSON | **PENDING LIVE AWS DEPLOYMENT** |
| [deny-public-s3-and-unencrypted.json](security/scp/deny-public-s3-and-unencrypted.json) | `Security OU`, `Shared Services OU`, `Workloads OU` | Denies disabling S3 Public Access Block (except `AtlasIDP-BreakGlassAdmin`), denies public S3 ACLs, enforces `aws:SecureTransport: true`, and requires `AES256` or `aws:kms` on `PutObject`. | Authored & valid JSON | **PENDING LIVE AWS DEPLOYMENT** |

### 3.2 AWS Config Managed Rules Mapping (`Security` Account Aggregator)

| AWS Config Managed Rule | Mapped AtlasIDP Control / Terraform Source | Expected Evaluation Result Once Deployed | Cloud Status |
| :--- | :--- | :--- | :--- |
| `s3-account-level-public-access-blocks-periodic` | Account-level S3 Public Access Block + `DenyDisablingS3PublicAccessBlock` SCP | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `s3-bucket-public-read-prohibited` / `s3-bucket-public-write-prohibited` | `aws_s3_bucket_public_access_block` (`s3-replication`, `backend-bootstrap`, `phase1`) | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `s3-bucket-server-side-encryption-enabled` | SSE-KMS (`aws:kms`) on all S3 buckets + `DenyUnencryptedS3PutObject` SCP | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `s3-bucket-ssl-requests-only` | `DenyInsecureS3Transport` SCP + bucket policies in `backend-bootstrap` & `phase1` (add explicit bucket policy in `s3-replication` for non-SCP redundancy) | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `eks-secrets-encrypted` | `encryption_config` with `aws_kms_key.eks` in `modules/eks/main.tf` | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `eks-endpoint-no-public-access` | `eks_endpoint_public_access = false` across all 5 environment stacks | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `eks-cluster-logging-enabled` | `enabled_cluster_log_types = ["api", "audit", "authenticator", "controllerManager", "scheduler"]` | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `rds-storage-encrypted` & `rds-instance-public-access-check` | `storage_encrypted = true` (KMS CMK) and `publicly_accessible = false` (`modules/database/main.tf`) | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `cmk-backing-key-rotation-enabled` | `enable_key_rotation = true` across all 8 KMS CMK resources | `COMPLIANT` | **PENDING LIVE AWS DEPLOYMENT** |
| `cloudtrail-enabled` & `vpc-flow-logs-enabled` | Org CloudTrail (`Security` account) + `aws_flow_log.this` (`modules/vpc/main.tf`) | `COMPLIANT` (requires `Security` account Org CloudTrail deployment) | **PENDING LIVE AWS DEPLOYMENT** |
| `required-tags` | `default_tags` across environment providers (`Project`, `Environment`, `Team`, `Service`, `Region`, `Owner`, `ManagedBy`) | `COMPLIANT` (reconcile `Team`/`Service`/`Region` vs `CostCenter` naming between Terraform `default_tags` and `docs/finops-report.md`) | **PENDING LIVE AWS DEPLOYMENT** |

### 3.3 AWS Security Hub Standards (`FSBP` & `CIS`)

| Security Hub Control | Requirement | AtlasIDP Technical Mapping | Cloud Status |
| :--- | :--- | :--- | :--- |
| **`IAM.1` / `IAM.3` / `IAM.4`** | No root access keys; no unused IAM user keys; MFA enabled | Zero-static-key OIDC architecture (`modules/iam/main.tf`) + SSO/MFA + hardware MFA on `AtlasIDP-BreakGlassAdmin` | **PENDING LIVE AWS DEPLOYMENT** |
| **`S3.1` / `S3.4` / `S3.5` / `S3.8`** | Account/bucket Public Access Block, KMS encryption, SSL-only | `modules/s3-replication/main.tf`, `backend-bootstrap/main.tf`, `deny-public-s3-and-unencrypted.json` | **PENDING LIVE AWS DEPLOYMENT** |
| **`EKS.1` / `EKS.2`** | Private EKS endpoint; all control-plane logs enabled | `endpoint_public_access = false` + 5 control-plane log types (`modules/eks/main.tf`) | **PENDING LIVE AWS DEPLOYMENT** |
| **`RDS.2` / `RDS.3` / `RDS.23`** | Not publicly accessible, encrypted at rest, IAM auth enabled | `publicly_accessible = false`, `storage_encrypted = true`, `iam_database_authentication_enabled = true` | **PENDING LIVE AWS DEPLOYMENT** |
| **`KMS.4`** | Annual KMS CMK key rotation enabled | `enable_key_rotation = true` across all KMS CMKs | **PENDING LIVE AWS DEPLOYMENT** |
| **`EC2.8` / `EC2.6`** | IMDSv2 enforced; VPC Flow Logs enabled | VPC Flow Logs (`modules/vpc/main.tf`) **PASS**; EKS node IMDSv2 launch template **Code Gap** (`TB5-S1`) | **PENDING LIVE AWS DEPLOYMENT** |

### 3.4 Amazon GuardDuty Protection Plans (`Security` Delegated Admin)

| GuardDuty Feature | Monitored Signal / Finding Families | AtlasIDP Integration & Readiness | Cloud Status |
| :--- | :--- | :--- | :--- |
| **Foundational / CloudTrail / VPC Flow Logs** | `UnauthorizedAccess:IAMUser/MaliciousIPCaller`, anomalous `AssumeRoleWithWebIdentity`, crypto-mining DNS | Incident runbook steps documented in [docs/runbooks/security-incident.md](docs/runbooks/security-incident.md) (`EmergencyDenyAll`, `list-findings`) | **PENDING LIVE AWS DEPLOYMENT** |
| **EKS Protection (Audit Log & Runtime Monitoring)** | `Execution:Kubernetes/ExecInPod`, privileged pod/host-mount detections | Kyverno policies (`require-non-root.yaml`, `require-security-context.yaml`, `require-namespace-quota.yaml`) already exempt `amazon-guardduty` DaemonSet namespace | **PENDING LIVE AWS DEPLOYMENT** |
| **S3 Protection** | Anomalous `GetObject` / `PutBucketPolicy` / Tor exit-node data access on model artifact & state buckets | Covers `atlasidp-model-artifacts-*` and `atlasidp-terraform-state-ap-south-1` | **PENDING LIVE AWS DEPLOYMENT** |
| **RDS Protection** | Anomalous Aurora PostgreSQL login attempts in `ap-south-1` and `ap-southeast-2` | Covers `atlasidp-prod-mumbai-aurora` & `atlasidp-prod-sydney-aurora` | **PENDING LIVE AWS DEPLOYMENT** |

---

## 4. GitHub Branch Protection, Environment Approvals & OIDC Compliance

### 4.1 In-Repo CI/CD & OIDC Controls (Verified in Code)

| Control | Source File | Observed Configuration | Status |
| :--- | :--- | :--- | :--- |
| **OIDC Identity Federation (No Static Keys)** | [mlops-ci.yml](.github/workflows/mlops-ci.yml), [deploy.yml](platform/templates/mlops-service/skeleton/.github/workflows/deploy.yml), [modules/iam/main.tf](infrastructure/modules/iam/main.tf) | `aws-actions/configure-aws-credentials@v4` with `id-token: write`, `aud == sts.amazonaws.com`, `max_session_duration = 3600`. | **PASS** *(Hardening note: remove `pull_request` from default `github_allowed_refs` in `modules/iam/variables.tf`)* |
| **Least-Privilege Workflow Token Permissions** | [.github/workflows/mlops-ci.yml](.github/workflows/mlops-ci.yml), [.github/workflows/terraform-pr.yml](.github/workflows/terraform-pr.yml) | Top-level `permissions: contents: read`; `id-token: write` scoped to OIDC ECR/AWS jobs; `security-events: write` scoped to SARIF uploads. | **PASS** |
| **Pre-Merge IaC & Container Security Gates** | [terraform-pr.yml](.github/workflows/terraform-pr.yml), [mlops-ci.yml](.github/workflows/mlops-ci.yml) | `terraform fmt -check`, `terraform validate` (14 dirs), Checkov (`soft_fail: false`, exit `0`), `pytest`, Trivy (`CRITICAL,HIGH`, `exit-code: "1"`, `ignore-unfixed: true`). | **PASS** |
| **Manual Production Promotion Gate** | [mlops-ci.yml](.github/workflows/mlops-ci.yml), [deploy.yml](platform/templates/mlops-service/skeleton/.github/workflows/deploy.yml) | `production-approval` / `deploy-production` jobs require GitHub `environment: production` before GitOps tag bump. | **PASS (In Workflow)** |

### 4.2 Remote GitHub Repository Settings (**PUSHED PRIVATE — PARTIAL ON GITHUB FREE**)

> Repository is live at `https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform` (`Private`, `main` synced). Live GitHub Actions runs `48561034914` (`MLOps Service CI/CD`) and `48558640499` (`Terraform PR Validation`) passed with SARIF reports archived as workflow artifacts (`trivy-results-sarif`, `checkov-results-sarif`); GitHub Free restricts native branch protection (`HTTP 403`) and GHAS Code Scanning on private repositories until made Public or upgraded to GitHub Pro:

| GitHub Control | Target Configuration | Observed Status (`gh api`) | Status |
| :--- | :--- | :--- | :--- |
| **Branch Protection (`main`)** | Require Pull Request before merging (`>= 1` approval, dismiss stale reviews, require `CODEOWNERS` review for `security/**`, `.github/workflows/**`, `infrastructure/modules/iam/**`), disallow force pushes & deletions. | `gh api repos/.../branches/main/protection` → `HTTP 403` (`Upgrade to GitHub Pro or make this repository public`) | **BLOCKED BY PRIVATE FREE TIER** |
| **Required Status Checks** | Require `Terraform Format Check`, `Terraform Validate`, `Checkov IaC Security Scan`, `Unit Tests (pytest)`, and `Docker Build & Trivy Scan` to pass prior to merge. | Workflows passing live on GitHub (`48561034914`, `48558640499`); enforcement requires branch protection (`Public` / `Pro`) | **CI PASSING / ENFORCEMENT PENDING** |
| **`production` Environment Protection** | Require `>= 1` reviewer from `platform-engineering` / `sre-reliability` / `cloud-security`; restrict deployment branches to `main` only. | `environments` empty (`total_count: 0`); `production-approval` job in workflow | **PENDING REMOTE CONFIG / PUBLIC OR PRO** |
| **Secret Scanning & Code Scanning** | Enable GitHub Secret Scanning + Push Protection + Code Scanning SARIF alerts. | `security_and_analysis: null` on Private Free; SARIF reports preserved via workflow artifacts | **PARTIAL (ARTIFACTS ARCHIVED)** |

---

## 5. Prioritized Remaining Remediation Roadmap

| Priority | Item | Target File(s) | Verification Command |
| :--- | :--- | :--- | :--- |
| **P1 (Code Fix)** | Add `aws_launch_template` enforcing IMDSv2 (`http_tokens = "required"`, `http_put_response_hop_limit = 1`) on `aws_eks_node_group.this`, and set `default = false` for `endpoint_public_access`. | `infrastructure/modules/eks/main.tf`, `infrastructure/modules/eks/variables.tf` | `checkov --config-file security/checkov/.checkov.yaml -d infrastructure/modules/eks --check CKV_AWS_79,CKV_AWS_341` |
| **P1 (Code Fix)** | Remove `pull_request` from default `github_allowed_refs` for CI/CD write roles. | `infrastructure/modules/iam/variables.tf` | `grep -n -A8 "github_allowed_refs" infrastructure/modules/iam/variables.tf` |
| **P1 (Code Fix)** | Set `readOnlyRootFilesystem: true` (with `/tmp` `emptyDir`), `seccompProfile: RuntimeDefault`, and `automountServiceAccountToken: false` on local `k8s/deployment.yaml` (`KSV-0014`); point Argo CD `ApplicationSet` to `gitops/clusters/<cluster>` overlays. | `applications/mlops-service/k8s/deployment.yaml`, `gitops/argocd/mlops-application.yaml` | `trivy fs --scanners misconfig --severity CRITICAL,HIGH applications/mlops-service/k8s/deployment.yaml` |
| **P2 (Local Cluster)** | Install Kyverno on `kind-atlasidp-local`, apply `security/kyverno/*.yaml`, and verify rejection of `non-compliant-test-pod.yaml` & acceptance of `compliant-test-pod.yaml`. | `security/kyverno/*.yaml` | `kubectl apply -f security/kyverno/examples/non-compliant-test-pod.yaml --dry-run=server` |
| **P2 (Code Fix)** | Address remaining advisory Checkov checks: `log_retention_days >= 365` (`CKV_AWS_338`), S3 access logging & TLS bucket policy (`CKV_AWS_18`), staging RDS deletion protection (`CKV_AWS_139`), Postgres query logging (`CKV2_AWS_27`), AWS Backup plan (`CKV2_AWS_8`), pinned AZs (`CKV_AWS_394`), and `.checkov.yaml` comment updates (`CKV_AWS_38` / `CKV_AWS_58` / `CKV_AWS_37`). | `infrastructure/modules/{s3-replication,database,vpc}/main.tf`, `infrastructure/environments/staging/variables.tf`, `security/checkov/.checkov.yaml` | `checkov --config-file security/checkov/.checkov.yaml -d infrastructure` |
| **P3 (GitHub + AWS)** | Push repo to GitHub and configure `main` branch protection + `production` reviewers + Secret Scanning; upon Phase 9 approval, attach `security/scp/*.json` to OUs and enable CloudTrail, GuardDuty, Security Hub, and AWS Config in `Security` account. | GitHub Repository Settings + AWS `Management`/`Security` Accounts | `gh api` checks + `aws organizations/guardduty/securityhub/configservice` checks |
