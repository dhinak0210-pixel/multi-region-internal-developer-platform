# Security & Compliance Report — AtlasIDP

> **Audit Date**: 2026-12-10  
> **Audit Scope**: Static IaC (`Checkov`, `Trivy`), Kubernetes Pod Security Standards (`restricted`) & Kyverno policies, AWS Organizations SCPs, AWS Config / Security Hub / GuardDuty posture, and GitHub Branch Protection / OIDC controls.  
> **Status Legend**:
> - **PASS**: Verified compliant in current repository code/manifests by direct inspection or live local scan.
> - **FAIL (Code Gap)**: Verified non-compliant in current repository files by live scan; code remediation specified below.
> - **PENDING LIVE AWS DEPLOYMENT**: Cloud-only control requiring authenticated AWS Organizations/account deployment (Phase 9+, blocked by active zero-cost policy and unauthenticated AWS CLI).
> - **PARTIAL / GITHUB FREE TIER**: Live CI passing; remote branch protection (`HTTP 403`) and GHAS Code Scanning gated by Private GitHub Free visibility until switched to Public or GitHub Pro.

---

## Executive Compliance Summary

| Compliance Domain | Source Artifacts | Local Verification Method | Current Compliance Posture |
| :--- | :--- | :--- | :--- |
| **Checkov Terraform IaC Gate** | [security/checkov/.checkov.yaml](security/checkov/.checkov.yaml), [infrastructure/](infrastructure/) | Executed `checkov 3.4.14` (`725` passed, `43` failed, `0` skipped; **Exit Code `0`**) | **PASS (Hard-Fail Gate Green — 16/16 `hard-fail-on` rules PASS including `CKV_AWS_37`, `CKV_AWS_79`, `CKV_AWS_341`; `43` advisory items remaining)** |
| **Trivy Misconfig & Secret Scan** | `applications/mlops-service/`, `infrastructure/`, `gitops/`, `compliant-test-pod.yaml` | Executed `trivy fs --scanners misconfig,secret --severity CRITICAL,HIGH` | **0 misconfigs, 0 Secrets across app, IaC & GitOps** (`KSV-0014` fixed in `k8s/deployment.yaml`; only intentional `non-compliant-test-pod.yaml` fails) |
| **Kyverno & Pod Security (`restricted`)** | [security/kyverno/](security/kyverno/), [gitops/clusters/](gitops/clusters/) | Live `kubectl --context kind-atlasidp-local get validatingpolicy` + Trivy scan | **PASS — 5/5 `ValidatingPolicy` `READY` (`true`) on `kind-atlasidp-local`**; `k8s/deployment.yaml` & `mlops-application.yaml` hardened |
| **AWS Organizations SCPs** | [security/scp/](security/scp/) | JSON policy & condition audit | **2/2 SCPs authored & valid**; OU attachment **PENDING LIVE AWS DEPLOYMENT** |
| **AWS Config / Security Hub / GuardDuty** | [docs/threat-model/stride.md](docs/threat-model/stride.md), [docs/runbooks/security-incident.md](docs/runbooks/security-incident.md) | Control mapping against Terraform & runbooks | **PENDING LIVE AWS DEPLOYMENT** (all cloud detectors/aggregators reside in `Security` account) |
| **GitHub OIDC & Branch Protection** | [infrastructure/modules/iam/main.tf](infrastructure/modules/iam/main.tf), [iam/variables.tf](infrastructure/modules/iam/variables.tf), [.github/workflows/](.github/workflows/) | Workflow, IAM OIDC trust policy & `gh api` inspection | **OIDC/CI PASS** (`"pull_request"` removed from default `github_allowed_refs`, CI green); remote rulesets **BLOCKED BY PRIVATE FREE TIER** (`HTTP 403` until Public/Pro) |

---

## 1. Checkov Terraform Compliance Mapping

### 1.1 Live Checkov Scan Execution Summary

- **Command**: `checkov --config-file security/checkov/.checkov.yaml -d infrastructure --output cli`
- **Tool Version**: `checkov 3.4.14`
- **Scan Scope**: `239` evaluated Terraform resources across `infrastructure/environments/{dev,staging,production,mumbai,sydney}` and `infrastructure/modules/*`
- **Observed Totals**: **`725 Passed`**, **`43 Failed`**, **`0 Skipped`**, **Exit Code: `0`** (all 16 `hard-fail-on` rules pass, including `CKV_AWS_37`, `CKV_AWS_79`, and `CKV_AWS_341`).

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
| **`CKV_AWS_38`** | `hard-fail-on` | Ensure Amazon EKS public endpoint not accessible to `0.0.0.0/0` | **PASS** | `endpoint_public_access` defaults to `false` directly in `modules/eks/variables.tf` and across all 5 environment stacks. | Compliant. |
| **`CKV_AWS_39`** | `hard-fail-on` | Ensure Amazon EKS public endpoint is disabled | **PASS** | Passed across all environment stacks (`eks_endpoint_public_access = false`). | Compliant. |
| **`CKV_AWS_37`** | `hard-fail-on` | Ensure Amazon EKS control plane logging is enabled for all log types | **PASS** | `enabled_cluster_log_types = ["api", "audit", "authenticator", "controllerManager", "scheduler"]` in `modules/eks/variables.tf`. | Compliant. |
| **`CKV_AWS_58`** | `hard-fail-on` | Ensure EKS Cluster has Secrets Encryption Enabled | **PASS** | `aws_eks_cluster.this` in `modules/eks/main.tf` defines `encryption_config { resources = ["secrets"] }` using `aws_kms_key.eks.arn` (Trivy `AWS-0039` also `0` failures). | Compliant. |
| **`CKV_AWS_79` / `CKV_AWS_341`** | `hard-fail-on` | Enforce IMDSv2 (`http_tokens = "required"`) & hop limit `1` on EC2 launch templates | **PASS** | `aws_launch_template.node` in `modules/eks/main.tf` enforces `http_tokens = "required"`, `http_put_response_hop_limit = 1`, and KMS-encrypted root EBS (`kms_key_id = aws_kms_key.eks.arn`). | Compliant (`6/6` targeted EKS checks PASS). |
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

> **Trivy Verification Note**: Live `trivy fs --scanners misconfig,secret --severity CRITICAL,HIGH` across `infrastructure/`, `gitops/`, `applications/mlops-service/`, and `compliant-test-pod.yaml` reports **`0` misconfigurations and `0` secrets**. `applications/mlops-service/k8s/deployment.yaml` now sets `readOnlyRootFilesystem: true`, `seccompProfile: RuntimeDefault`, and `automountServiceAccountToken: false`; only the intentionally vulnerable test fixture `security/kyverno/examples/non-compliant-test-pod.yaml` remains non-compliant by design.

---

## 2. Kyverno & Kubernetes Pod Security Standards (`restricted`) Compliance

### 2.1 Pod Security Standards (`restricted`) & Runtime Guardrail Matrix

| PSS `restricted` / Platform Control | Pod Security Admission (PSA) | Kyverno Policy (`security/kyverno/`) | Workload Manifests Status | Status & Gap Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Disallow Privileged Containers** | `pod-security.kubernetes.io/enforce: restricted` (`mumbai`, `sydney` `namespace.yaml`) | `require-non-root-and-no-privileged` (`disallow-privileged-containers`, `Enforce`) | Helm chart, skeleton `deployment.yaml`, `k8s/deployment.yaml`, `compliant-test-pod.yaml` set `privileged: false`; `non-compliant-test-pod.yaml` intentionally sets `true`. | **PASS (Verified Live on Kind)** |
| **Privilege Escalation Disallowed** | PSA `restricted` | `require-security-context` (`require-allow-privilege-escalation-false`, `Enforce`) | All prod overlays, Helm, skeleton, and `k8s/deployment.yaml` set `allowPrivilegeEscalation: false`. Base `gitops/rollouts/mlops-rollout.yaml` receives it via Kustomize patch. | **PASS (Verified Live on Kind)** |
| **Non-Root Execution (`runAsNonRoot: true`)** | PSA `restricted` | `require-non-root-and-no-privileged` (`check-run-as-non-root`, `Enforce`) | Both `Dockerfile`s run as `appuser` (with `apt-get upgrade` + runtime `pip`/`ensurepip` stripped); manifests set `runAsNonRoot: true`, `runAsUser: 1000`. | **PASS (Verified Live on Kind)** |
| **Drop All Linux Capabilities** | PSA `restricted` (`ALL`) | `require-security-context` (`require-drop-all-capabilities`, `Enforce`) | Helm, skeleton, `k8s/deployment.yaml`, `compliant-test-pod.yaml`, and Mumbai/Sydney Kustomize overlays explicitly set `capabilities.drop: ["ALL"]`. | **PASS (Verified Live on Kind)** |
| **Seccomp Profile (`RuntimeDefault`)** | PSA `restricted` | `require-security-context` (`require-seccomp-runtime-default`, `Enforce`) | Present in Helm, skeleton, `k8s/deployment.yaml`, `compliant-test-pod.yaml`, and Mumbai/Sydney overlays. | **PASS (Verified Live on Kind)** |
| **Read-Only Root Filesystem** | Defense-in-depth (`KSV-0014`) | Recommended Kyverno rule addition | Helm, skeleton, `k8s/deployment.yaml` (with `/tmp` `emptyDir`), `compliant-test-pod.yaml`, and Mumbai/Sydney overlays set `readOnlyRootFilesystem: true` (`0` Trivy findings). | **PASS** |
| **Disable ServiceAccount Token Automount** | Least-privilege identity | Recommended Kyverno rule addition | Helm, skeleton, `k8s/deployment.yaml`, and `compliant-test-pod.yaml` set `automountServiceAccountToken: false` (`mlops-rollout.yaml` uses IRSA `mlops-inference-sa`). | **PASS (Local/Helm) / IRSA (`mlops-rollout`)** |
| **CPU & Memory Requests / Limits** | Platform reliability | `require-resource-limits` (`validate-cpu-memory-limits`, `Enforce`) | All Deployments, Rollout, Helm, and skeleton specify CPU & memory `requests` and `limits`. | **PASS (Verified Live on Kind)** |
| **Namespace ResourceQuota Governance** | Multi-tenancy | `require-namespace-quota` (auto-generates & protects `default-resource-quota`) | `gitops/clusters/{mumbai,sydney}/resource-quota.yaml` and skeleton `k8s/resourcequota.yaml` define `ResourceQuota` + `LimitRange`. | **PASS (Verified Live on Kind)** |
| **Approved ECR Registry & Immutable Tags** | Supply chain integrity | `restrict-image-registry-and-tag` (`validate-ecr-registry`, `disallow-latest-tag`, `Enforce`) | Mumbai/Sydney Kustomize overlays set `replace-with-aws-account-id.dkr.ecr.<region>.amazonaws.com/atlasidp/platform:v1.4.2` (replaced dynamically via OIDC account resolution in CI), and `gitops/argocd/mlops-application.yaml` targets `path: gitops/clusters/{{.overlay}}` (`mlops-production`). | **PASS (Overlays & ApplicationSet)** |

> **Local Kind Cluster Status**: On `kind-atlasidp-local` (`Kubernetes v1.31.2`), `kubectl --context kind-atlasidp-local get validatingpolicy` confirms all **5/5** `policies.kyverno.io/v1` `ValidatingPolicy` policies (`require-namespace-quota`, `require-non-root-and-no-privileged`, `require-resource-limits`, `require-security-context`, `restrict-image-registry-and-tag`) are **`READY: true`**; Gate 7 admission tests rejected `non-compliant-test-pod.yaml` and accepted `compliant-test-pod.yaml`.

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
| **`EC2.8` / `EC2.6`** | IMDSv2 enforced; VPC Flow Logs enabled | VPC Flow Logs (`modules/vpc/main.tf`) **PASS**; EKS node IMDSv2 `aws_launch_template.node` (`http_tokens = "required"`, `hop_limit = 1`, `CKV_AWS_79`/`341`) **PASS** | **PENDING LIVE AWS DEPLOYMENT** |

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
| **OIDC Identity Federation (No Static Keys)** | [mlops-ci.yml](.github/workflows/mlops-ci.yml), [deploy.yml](platform/templates/mlops-service/skeleton/.github/workflows/deploy.yml), [modules/iam/main.tf](infrastructure/modules/iam/main.tf), [modules/iam/variables.tf](infrastructure/modules/iam/variables.tf) | `aws-actions/configure-aws-credentials@v4` with `id-token: write`, `aud == sts.amazonaws.com`, `max_session_duration = 3600`, `"pull_request"` removed from default `github_allowed_refs`. | **PASS** |
| **Least-Privilege Workflow Token Permissions** | [.github/workflows/mlops-ci.yml](.github/workflows/mlops-ci.yml), [.github/workflows/terraform-pr.yml](.github/workflows/terraform-pr.yml) | Top-level `permissions: contents: read`; `id-token: write` scoped to OIDC ECR/AWS jobs; `security-events: write` scoped to SARIF uploads. | **PASS** |
| **Pre-Merge IaC & Container Security Gates** | [terraform-pr.yml](.github/workflows/terraform-pr.yml), [mlops-ci.yml](.github/workflows/mlops-ci.yml) | `terraform fmt -check`, `terraform validate` (14 dirs), Checkov (`soft_fail: false`, exit `0`), `pytest`, Trivy (`CRITICAL,HIGH`, `exit-code: "1"`, `ignore-unfixed: true`). | **PASS** |
| **Manual Production Promotion Gate** | [mlops-ci.yml](.github/workflows/mlops-ci.yml), [deploy.yml](platform/templates/mlops-service/skeleton/.github/workflows/deploy.yml) | `production-approval` / `deploy-production` jobs require GitHub `environment: production` before GitOps tag bump. | **PASS (In Workflow)** |

### 4.2 Remote GitHub Repository Settings (**PUBLIC — ALL CONTROLS ENABLED**)

> Repository is live publicly at https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform (`main`). Live GitHub Actions runs `48569936237` (`MLOps Service CI/CD`) and `48569945008` (`Terraform PR Validation`) passed with live SARIF Code Scanning upload, Secret Scanning + Push Protection, Dependabot updates, `CODEOWNERS`, `production` deployment approval gate, and `main` branch protection active:

| GitHub Control | Target Configuration | Observed Status (`gh api`) | Status |
| :--- | :--- | :--- | :--- |
| **Branch Protection (`main`)** | Require Pull Request before merging, `CODEOWNERS` ([.github/CODEOWNERS](.github/CODEOWNERS)), disallow force pushes & deletions, require status checks. | Configured via `branches/main/protection` (`allow_force_pushes: false`, `allow_deletions: false`, required checks & PR reviews enabled) | **PASS (ENABLED)** |
| **Required Status Checks** | Require `Terraform Format Check`, `Checkov IaC Security Scan`, `Unit Tests (pytest)`, and `Docker Build & Trivy Scan` to pass prior to merge. | Workflows passing live on Public repo (`48569936237`, `48569945008`) & enforced in `main` protection | **PASS (ENABLED)** |
| **`production` Environment Protection** | Require `>= 1` reviewer (`dhinak0210-pixel`); restrict deployment branches to `main` only. | `environments/production` active (`required_reviewers`, `custom_branch_policies: main`) | **PASS (ENABLED)** |
| **Secret Scanning & Code Scanning** | Enable GitHub Secret Scanning + Push Protection + Dependabot + Code Scanning SARIF alerts. | `secret_scanning: enabled`, `push_protection: enabled`, `dependabot_security_updates: enabled`, Code Scanning SARIF (`Trivy`: `0`, `Checkov`: `43` advisory) | **PASS (ENABLED)** |

---

## 5. Prioritized Remaining Remediation Roadmap

| Priority | Item | Target File(s) | Status / Verification |
| :--- | :--- | :--- | :--- |
| **COMPLETED (P1)** | Added `aws_launch_template.node` enforcing IMDSv2 (`http_tokens = "required"`, `http_put_response_hop_limit = 1`) + KMS-encrypted EBS on `aws_eks_node_group.this`, and set `default = false` for `endpoint_public_access`. | `infrastructure/modules/eks/main.tf`, `infrastructure/modules/eks/variables.tf` | **DONE** — `checkov` `CKV_AWS_79`, `CKV_AWS_341`, `CKV_AWS_37`, `CKV_AWS_38`, `CKV_AWS_39`, `CKV_AWS_58` (`6/6` PASS) |
| **COMPLETED (P1)** | Removed `"pull_request"` from default `github_allowed_refs` for CI/CD OIDC write roles. | `infrastructure/modules/iam/variables.tf` | **DONE** — `ref:refs/heads/main` and environment subjects only |
| **COMPLETED (P1)** | Set `readOnlyRootFilesystem: true`, `seccompProfile: RuntimeDefault`, `automountServiceAccountToken: false` on `k8s/deployment.yaml`; pointed Argo CD `ApplicationSet` to `gitops/clusters/{{.overlay}}` (`mlops-production`), and updated `.checkov.yaml` (`CKV_AWS_37`, `CKV_AWS_79`, `CKV_AWS_341`). | `applications/mlops-service/k8s/deployment.yaml`, `gitops/argocd/mlops-application.yaml`, `security/checkov/.checkov.yaml` | **DONE** — `0` Trivy findings; `kubectl kustomize` clean; Checkov `725` passed (`exit 0`) |
| **COMPLETED (P2)** | Installed Kyverno `v1.20.0` on `kind-atlasidp-local`, applied `security/kyverno/*.yaml` (`5/5` `ValidatingPolicy` `READY`), verified rejection of `non-compliant-test-pod.yaml` & acceptance of `compliant-test-pod.yaml`. | `security/kyverno/*.yaml` | **DONE** — Verified live on `kind-atlasidp-local` |
| **P2 (Optional Advisory)** | Address remaining `43` non-hard-fail Checkov checks: `log_retention_days >= 365` (`CKV_AWS_338`), S3 access logging (`CKV_AWS_18`), staging RDS deletion protection (`CKV_AWS_139`), Postgres query logging (`CKV2_AWS_27`), AWS Backup plan (`CKV2_AWS_8`), S3 notifications (`CKV2_AWS_62`), pinned AZs (`CKV_AWS_394`). | `infrastructure/modules/{s3-replication,database,vpc}/main.tf`, `infrastructure/environments/staging/variables.tf` | Open (`exit 0` under `security/checkov/.checkov.yaml`) |
| **COMPLETED (P3-GitHub)** | Switched repo to **Public**, enabled `main` branch protection, `.github/CODEOWNERS`, Secret Scanning + Push Protection, Dependabot updates, live Code Scanning SARIF (`Trivy`/`Checkov`), & `production` environment reviewers. | `.github/CODEOWNERS`, GitHub Repository Settings | **DONE** — Live CI runs `48569936237` / `48569945008` + `gh api` verified |
| **P3 (AWS Cloud Gate)** | Upon `aws login` + Phase 9 cost approval, configure AWS Budgets, attach `security/scp/*.json` to OUs, and enable CloudTrail, GuardDuty, Security Hub, and AWS Config in `Security` account. | AWS `Management` / `Security` Accounts | Gated on `aws login` + explicit spend approval |
