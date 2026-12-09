# Security Architecture & Policy — AtlasIDP

> **Scope**: Security architecture, identity federation, encryption standards, Kubernetes admission guardrails, AWS Organizations perimeters, vulnerability management, and verification procedures for **AtlasIDP** (Multi-Region Self-Service Internal Developer Platform on AWS) across `ap-south-1` (Mumbai Primary), `ap-southeast-2` (Sydney DR Standby), and `us-east-1` (AWS global control-plane services).

---

## 1. Security Architecture & Defense-in-Depth

AtlasIDP implements a **four-layer defense-in-depth model** spanning developer self-service scaffolding, shift-left Infrastructure-as-Code (IaC) and container gates, Kubernetes runtime admission control, and AWS Organizations account perimeters (see [platform/policies/guardrails.md](platform/policies/guardrails.md) and [docs/architecture/architecture.md](docs/architecture/architecture.md)).

### Multi-Account AWS Organizations Isolation (6 Accounts / 3 OUs)

| Organizational Unit | AWS Account | Security Responsibility & Isolation Boundary |
| :--- | :--- | :--- |
| **Root** | `Management` | Billing, AWS Organizations governance, Control Tower baselines, and SCP attachment. Zero application workloads permitted. |
| **Security OU** | `Security` | Delegated administrator for Amazon GuardDuty, AWS Security Hub, AWS Config aggregator, and immutable Organization CloudTrail / VPC Flow Logs. |
| **Shared Services OU** | `Shared Services` | Hosts Backstage IDP control plane, primary Amazon ECR hub (`atlasidp/platform`), GitHub Actions OIDC IAM roles, hub Argo CD controller, AMP/AMG, and Transit Gateway hub. |
| **Workloads OU** | `Development`, `Staging`, `Production` | Environment-isolated runtime accounts running regional VPCs, Amazon EKS clusters, Aurora PostgreSQL Global Database, DynamoDB Global Tables, and KMS-encrypted S3 artifact buckets. |

### Four-Layer Guardrail Enforcement Matrix

| Layer | Enforcement Control | Trigger Point | Canonical Source |
| :--- | :--- | :--- | :--- |
| **1. Golden Path Portal** | Backstage Scaffolder + Schema Validation | Service creation | [template.yaml](platform/templates/mlops-service/template.yaml), [catalog-entities.yaml](platform/backstage/catalog-entities.yaml) |
| **2. Shift-Left CI Gates** | Terraform `fmt`/`validate`, Checkov (`soft-fail: false`), Trivy (`CRITICAL,HIGH`, `exit-code: "1"`), `pytest` | Pull Request & `main` push | [.checkov.yaml](security/checkov/.checkov.yaml), [terraform-pr.yml](.github/workflows/terraform-pr.yml), [mlops-ci.yml](.github/workflows/mlops-ci.yml) |
| **3. Cluster Admission & Runtime** | Kyverno `ClusterPolicy` (`Enforce`), Pod Security Admission (`restricted`), `ResourceQuota` & `LimitRange` | Kubernetes admission & background audit | [security/kyverno/](security/kyverno/), [gitops/clusters/mumbai/](gitops/clusters/mumbai/), [gitops/clusters/sydney/](gitops/clusters/sydney/) |
| **4. Cloud Account Perimeter** | AWS Organizations SCPs, KMS CMKs, IMDSv2, IAM OIDC / IRSA / EKS Pod Identity | Every AWS API call & resource access | [security/scp/](security/scp/), [infrastructure/modules/iam/main.tf](infrastructure/modules/iam/main.tf) |

---

## 2. OIDC Zero-Static-Key Policy

AtlasIDP **strictly prohibits** storing long-lived AWS IAM user access keys (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`) in GitHub Secrets, Backstage configuration, container images, or Kubernetes Secrets.

### 2.1 GitHub Actions to AWS OIDC Federation

Defined in [infrastructure/modules/iam/main.tf](infrastructure/modules/iam/main.tf) and [infrastructure/modules/iam/variables.tf](infrastructure/modules/iam/variables.tf), and invoked by [.github/workflows/mlops-ci.yml](.github/workflows/mlops-ci.yml) and [deploy.yml](platform/templates/mlops-service/skeleton/.github/workflows/deploy.yml):

- **OIDC Identity Provider**: `aws_iam_openid_connect_provider.github` (`https://token.actions.githubusercontent.com`) configured with audience `sts.amazonaws.com` and GitHub OIDC TLS thumbprints (`6938fd4d98bab03faadb97b34396831e3780aea1`, `1c58a3a8518e8759bf075b76b750d4f2df264fcd`).
- **Least-Privilege Workflow Permissions**:
  - Top-level workflow permissions default to `contents: read`.
  - `id-token: write` is granted solely on jobs that exchange OIDC tokens via `aws-actions/configure-aws-credentials@v4` (e.g., `push-to-ecr` in `mlops-ci.yml`), while `security-events: write` is isolated to SARIF-uploading scan jobs (`build-and-scan`, `checkov-scan`).
- **Trust Policy Constraints (`aws_iam_role.github_cicd`)**:
  - `max_session_duration = 3600` (1 hour maximum).
  - `StringEquals` enforces `token.actions.githubusercontent.com:aud == "sts.amazonaws.com"`.
  - `StringLike` restricts `token.actions.githubusercontent.com:sub` to authorized `github_repositories` (`atlasidp/atlasidp`, `atlasidp/platform-gitops` by default) and `github_allowed_refs` (`ref:refs/heads/main`, `environment:dev`, `environment:staging`, `environment:production`, `pull_request`).
  - *Hardening Standard*: Production AWS credential roles should exclude `pull_request` subject claims and restrict write/push roles to `ref:refs/heads/main` and protected GitHub `environment:production` deployments.
- **Scoped CI/CD Permissions (`${var.name_prefix}-github-cicd-policy`)**:
  - **ECR**: `ecr:GetAuthorizationToken` (`*`) plus push/read actions scoped to `local.ecr_repository_arns` (`arn:aws:ecr:<region>:<account>:repository/atlasidp/*`) and KMS actions (`kms:Decrypt`, `kms:DescribeKey`, `kms:GenerateDataKey`) scoped to `var.ecr_kms_key_arns`.
  - **EKS**: Read-only cluster inspection (`eks:DescribeCluster`, `eks:DescribeNodegroup`, `eks:DescribeUpdate`, `eks:ListNodegroups`, `eks:ListUpdates`) scoped to `local.eks_cluster_arns`; workload deployment occurs via Argo CD GitOps pull rather than direct CI `kubectl apply`.
  - **Terraform Remote State**: S3 object/list operations scoped to `atlasidp-terraform-state-ap-south-1`, KMS actions scoped to `var.terraform_state_kms_key_arn`, and DynamoDB state locking scoped to `atlasidp-terraform-locks`.

### 2.2 EKS Workloads: IRSA & EKS Pod Identity

Defined in [infrastructure/modules/iam/main.tf](infrastructure/modules/iam/main.tf) and [infrastructure/modules/eks/main.tf](infrastructure/modules/eks/main.tf):

- **Cluster OIDC Issuer**: Every EKS cluster provisions `aws_iam_openid_connect_provider.this` tied to the cluster's OIDC issuer certificate.
- **Dual-Ready Service Role (`${var.name_prefix}-mlops-service-role`)**:
  - **IRSA**: `sts:AssumeRoleWithWebIdentity` requires `StringEquals` on both `:aud == "sts.amazonaws.com"` and `:sub == "system:serviceaccount:${var.mlops_namespace}:${var.mlops_service_account}"` (default `mlops-serving:mlops-service`).
  - **EKS Pod Identity**: When `enable_pod_identity = true`, `pods.eks.amazonaws.com` requires `StringEquals` on `aws:SourceAccount` and `ArnEquals` on `aws:SourceArn` matching the exact EKS cluster ARN (`max_session_duration = 3600`).
  - **Least Privilege (`mlops-s3-read-policy`)**: Grants read-only `s3:ListBucket`, `s3:GetBucketLocation`, `s3:GetObject`, `s3:GetObjectVersion`, `s3:GetObjectTagging`, plus `kms:Decrypt` and `kms:DescribeKey` strictly on the regional model artifacts bucket and CMK.
- **Zero-Token Default for Stateless Pods**: Workloads that do not call AWS APIs (`applications/mlops-service/helm/mlops/templates/deployment.yaml`, `platform/templates/mlops-service/skeleton/k8s/deployment.yaml`, `security/kyverno/examples/compliant-test-pod.yaml`) explicitly set `automountServiceAccountToken: false`.

### 2.3 Human Identity & Break-Glass Access

- Human operators authenticate through AWS IAM Identity Center (SSO) with mandatory MFA; persistent IAM user credentials are prohibited ([docs/threat-model/stride.md](docs/threat-model/stride.md)).
- Emergency cloud access uses `AtlasIDP-BreakGlassAdmin`, protected by hardware MFA and monitored via CloudWatch/CloudTrail security alerting ([docs/runbooks/security-incident.md](docs/runbooks/security-incident.md)).

---

## 3. Encryption & Key Management Standards (KMS, S3, ECR, Aurora)

All persistent data, container artifacts, database backups, logs, and Terraform state files require encryption at rest with AWS KMS Customer Managed Keys (CMKs) and encryption in transit over TLS.

| Data Store / Plane | At-Rest Encryption Standard | In-Transit Standard | Key Rotation & Access Controls | Source Reference |
| :--- | :--- | :--- | :--- | :--- |
| **KMS CMKs** | Dedicated CMKs per domain (`s3`, `ecr`, `rds`, `eks`, `vpc_logs`, `monitoring`, `state`, `phase1`) | AWS TLS 1.2+ APIs | `enable_key_rotation = true` enforced on every key (`CKV_AWS_7` hard-fail passes); explicit KMS key policies defined across all modules (`CKV2_AWS_64` passes); deletion window `7`–`30` days. | [eks/main.tf](infrastructure/modules/eks/main.tf), [database/main.tf](infrastructure/modules/database/main.tf), [backend-bootstrap/main.tf](platform/terraform/backend-bootstrap/main.tf) |
| **Amazon S3 (Model Artifacts)** | SSE-KMS (`aws:kms`, `bucket_key_enabled = true`) + KMS-encrypted CRR (`ap-south-1` → `ap-southeast-2`) | SCP `DenyInsecureS3Transport` (`aws:SecureTransport: false` denied) | All 4 Public Access Block flags `true`; versioning & lifecycle (`CKV2_AWS_61`) enabled; SCP denies public ACLs and unencrypted `PutObject`. | [s3-replication/main.tf](infrastructure/modules/s3-replication/main.tf), [deny-public-s3-and-unencrypted.json](security/scp/deny-public-s3-and-unencrypted.json) |
| **Amazon S3 (Terraform State)** | SSE-KMS (`aws_kms_key.state`, 30-day deletion window) + `BucketOwnerEnforced` | Bucket policy denies `aws:SecureTransport: false` and non-`AES256`/`aws:kms` `PutObject` | `prevent_destroy = true`, versioning `Enabled`, 365-day noncurrent retention, DynamoDB lock table with KMS SSE + PITR. | [backend-bootstrap/main.tf](platform/terraform/backend-bootstrap/main.tf) |
| **Amazon ECR** | `encryption_type = "KMS"` using `aws_kms_key.ecr` (explicit key policy) | HTTPS / TLS image pull & push | `image_tag_mutability = "IMMUTABLE"`, `scan_on_push = true`, automated CRR to `ap-southeast-2`. | [ecr/main.tf](infrastructure/modules/ecr/main.tf) |
| **Aurora PostgreSQL Global DB** | `storage_encrypted = true` with `aws_kms_key.rds`; Secrets Manager master password (`manage_master_user_password = true`) + Performance Insights & CloudWatch logs KMS-encrypted | `rds.force_ssl = 1` cluster parameter + IAM database authentication enabled | `publicly_accessible = false`, private subnet group, VPC CIDR / SG ingress restricted to TCP `5432`, `deletion_protection = true` in primary/DR/prod. | [database/main.tf](infrastructure/modules/database/main.tf) |
| **Monitoring & VPC Flow Logs** | CloudWatch Log Groups & SNS alert topic encrypted with `aws_kms_key.monitoring` and `aws_kms_key.vpc_logs` (`CKV_AWS_158` passes) | TLS to SNS & CloudWatch endpoints | KMS policies restrict CloudWatch Logs encryption context to account log groups; Flow Logs IAM policy scoped to exact log-group ARN. | [monitoring/main.tf](infrastructure/modules/monitoring/main.tf), [vpc/main.tf](infrastructure/modules/vpc/main.tf) |
| **EKS Control Plane & Secrets** | KMS CMK `encryption_config` (`resources = ["secrets"]`) via `aws_kms_key.eks` (`CKV_AWS_58` passes) and KMS-encrypted `/aws/eks/<cluster>/cluster` log group (`CKV_AWS_158` passes) | Private API endpoint (`eks_endpoint_public_access = false` across env stacks) + TLS | All 5 control-plane log types enabled (`api`, `audit`, `authenticator`, `controllerManager`, `scheduler`); IMDSv2 launch template on managed nodes tracked in [COMPLIANCE_REPORT.md](COMPLIANCE_REPORT.md). | [eks/main.tf](infrastructure/modules/eks/main.tf) |

---

## 4. Kyverno Admission Controls & Pod Security Standards

Every EKS workload namespace (`mlops-production`, `<team_name>-<environment>`) enforces Kubernetes **Pod Security Admission (PSA)** at the `restricted` level (`pod-security.kubernetes.io/enforce: restricted`, `audit: restricted`, `warn: restricted`) layered with **five Kyverno `ClusterPolicy` manifests** (`validationFailureAction: Enforce`, `background: true`):

1. **`require-non-root-and-no-privileged`** ([security/kyverno/require-non-root.yaml](security/kyverno/require-non-root.yaml)):
   - `check-run-as-non-root`: Requires `runAsNonRoot: true` across pods, `containers`, and `initContainers` (excludes `kube-system`, `amazon-guardduty`).
   - `disallow-privileged-containers`: Denies `privileged: true` and `allowPrivilegeEscalation: true`.
2. **`require-security-context`** ([security/kyverno/require-security-context.yaml](security/kyverno/require-security-context.yaml)):
   - `require-allow-privilege-escalation-false`: Mandates explicit `securityContext.allowPrivilegeEscalation: false` on all `containers`, `initContainers`, and `ephemeralContainers` (excludes `kube-system`, `amazon-guardduty`, `kyverno`).
   - `require-drop-all-capabilities`: Mandates `securityContext.capabilities.drop: ["ALL"]` on all container types.
   - `require-seccomp-runtime-default`: Mandates `seccompProfile.type: RuntimeDefault` at pod or container level.
3. **`require-resource-limits`** ([security/kyverno/require-resource-limits.yaml](security/kyverno/require-resource-limits.yaml)):
   - `validate-cpu-memory-limits`: Mandates CPU and memory `requests` and `limits` on all `containers` and `initContainers` (excludes `kube-system`).
4. **`require-namespace-quota`** ([security/kyverno/require-namespace-quota.yaml](security/kyverno/require-namespace-quota.yaml)):
   - `generate-default-resource-quota`: Auto-generates and synchronizes `default-resource-quota` (`requests.cpu: 8`, `requests.memory: 16Gi`, `limits.cpu: 16`, `limits.memory: 32Gi`, `pods: 40`, `services: 20`, `persistentvolumeclaims: 10`) on every non-excluded `Namespace`.
   - `enforce-resource-quota-spec`: Validates tenant `ResourceQuota` objects specify hard limits for CPU, memory, and pods.
   - `protect-default-resource-quota`: Denies `DELETE` operations on `default-resource-quota` except by `system:serviceaccount:kyverno:kyverno-background-controller`.
5. **`restrict-image-registry-and-tag`** ([security/kyverno/restrict-image-registry-and-tag.yaml](security/kyverno/restrict-image-registry-and-tag.yaml)):
   - `validate-ecr-registry`: Permits images solely from regional AtlasIDP ECR registries (`*.dkr.ecr.ap-south-1.amazonaws.com/*`, `*.dkr.ecr.ap-southeast-2.amazonaws.com/*`, `*.dkr.ecr.us-east-1.amazonaws.com/*`), excluding `kube-system`.
   - `disallow-latest-tag`: Blocks `:latest` and untagged images; requires immutable tags or `@sha256:` digests.

**Reference Verification Manifests**:
- Expected Accepted: [security/kyverno/examples/compliant-test-pod.yaml](security/kyverno/examples/compliant-test-pod.yaml)
- Expected Rejected: [security/kyverno/examples/non-compliant-test-pod.yaml](security/kyverno/examples/non-compliant-test-pod.yaml)

---

## 5. AWS Organizations Service Control Policies (SCPs)

SCPs act as immutable account-level guardrails that even local account `AdministratorAccess` roles cannot override:

1. **Regional Residency Lock** ([security/scp/deny-unauthorized-regions.json](security/scp/deny-unauthorized-regions.json) — `DenyUnauthorizedRegions`, attached to `Shared Services OU` and `Workloads OU`):
   - Denies all regional AWS API actions when `aws:RequestedRegion` is not in `["ap-south-1", "ap-southeast-2", "us-east-1"]`.
   - Explicitly preserves 17 global control-plane `NotAction` namespaces (`account:*`, `budgets:*`, `ce:*`, `cloudfront:*`, `globalaccelerator:*`, `health:*`, `iam:*`, `organizations:*`, `route53:*`, `route53domains:*`, `s3:GetAccountPublicAccessBlock`, `s3:ListAllMyBuckets`, `sts:*`, `support:*`, `trustedadvisor:*`, `waf:*`, `wafv2:*`).
   - Exempts `arn:aws:iam::*:role/OrganizationAccountAccessRole` and `arn:aws:iam::*:role/AtlasIDP-BreakGlassAdmin`.
2. **S3 Public Exposure & Encryption Lock** ([security/scp/deny-public-s3-and-unencrypted.json](security/scp/deny-public-s3-and-unencrypted.json), attached to `Security OU`, `Shared Services OU`, and `Workloads OU`):
   - `DenyDisablingS3PublicAccessBlock`: Blocks `s3:PutAccountPublicAccessBlock`, `s3:PutBucketPublicAccessBlock`, and `s3:DeletePublicAccessBlock` (except `AtlasIDP-BreakGlassAdmin`).
   - `DenyPublicS3BucketACLAndPolicy`: Blocks `s3:PutBucketAcl` and `s3:PutObjectAcl` with `public-read`, `public-read-write`, or `authenticated-read`.
   - `DenyUnencryptedS3PutObject` & `DenyInvalidS3EncryptionAlgorithm`: Requires `s3:x-amz-server-side-encryption` header equal to `AES256` or `aws:kms` on every `s3:PutObject`.
   - `DenyInsecureS3Transport`: Blocks all `s3:*` calls where `aws:SecureTransport` is `false`.

---

## 6. Secret Scanning, Dependency Hygiene & Vulnerability Reporting Policy

### 6.1 Automated Scanning Controls

- **IaC Static Analysis**: Checkov runs on every PR touching `infrastructure/` or `.checkov.yaml` via [.github/workflows/terraform-pr.yml](.github/workflows/terraform-pr.yml) (`soft_fail: false`), uploading SARIF to GitHub Code Scanning.
- **Container & Filesystem Vulnerability + Secret Scanning**:
  - Trivy (`aquasecurity/trivy-action@0.28.0`) gates every container build in [.github/workflows/mlops-ci.yml](.github/workflows/mlops-ci.yml) and scaffolded [deploy.yml](platform/templates/mlops-service/skeleton/.github/workflows/deploy.yml) with `severity: CRITICAL,HIGH`, `ignore-unfixed: true`, and `exit-code: "1"`, uploading SARIF before any OIDC ECR push runs.
  - Amazon ECR repositories enable `scan_on_push = true` ([infrastructure/modules/ecr/main.tf](infrastructure/modules/ecr/main.tf)).
  - Trivy secret and misconfiguration scanning (`trivy fs --scanners misconfig,secret`) validates Dockerfiles, Kubernetes YAML, and Terraform modules pre-commit.
  - GitHub Secret Scanning and Push Protection must be enabled on the upstream GitHub repository to block accidental commits of tokens, private keys, or database credentials.

### 6.2 Vulnerability Reporting & Disclosure Policy

- **Reporting Channels**:
  - Internal teams and platform contributors must report suspected vulnerabilities, leaked credentials, or guardrail bypasses privately to **Cloud Security (`cloud-security@atlasidp.internal` / `#atlas-security`)** or via **GitHub Private Vulnerability Reporting** (Security Advisories).
  - **Prohibited Actions**: Never open public GitHub issues, post secrets/tokens in Slack or PR comments, or bypass CI/Kyverno checks to expedite a release.
- **Triage & Remediation SLAs**:

| Severity | Examples | Triage SLA | Containment / Patch SLA | Operational Reference |
| :--- | :--- | :--- | :--- | :--- |
| **SEV-1 (Critical)** | Active exploitation, leaked IAM/OIDC/GitHub token, public S3 exposure, container escape (`Execution:Kubernetes/ExecInPod`) | `< 15 min` | Immediate IAM `EmergencyDenyAll` + `NetworkPolicy` isolation + secret rotation (`< 4 hr` resolution) | [security-incident.md](docs/runbooks/security-incident.md) |
| **SEV-2 (High)** | Fixable `CRITICAL`/`HIGH` CVE in base Python image or dependencies, Checkov `hard-fail-on` regression, PSS violation | `< 4 hr` | Blocked pre-merge / pre-ECR-push; hotfix rebuild & rollout `< 24 hr` | [mlops-ci.yml](.github/workflows/mlops-ci.yml) |
| **Medium** | Non-critical misconfiguration (e.g., log retention `< 365d`, missing S3 access log target) | `< 2 business days` | Remediated within `7 days` | [COMPLIANCE_REPORT.md](COMPLIANCE_REPORT.md) |
| **Low / Informational** | Defense-in-depth hardening enhancements | `< 5 business days` | Remediated within `30 days` | [COMPLIANCE_REPORT.md](COMPLIANCE_REPORT.md) |

---

## 7. Security Verification Commands

### 7.1 Local Static & Container Security Verification (Zero AWS Cost)

```bash
# 1. Validate Terraform formatting and syntax across environments & modules
terraform -chdir=infrastructure/environments/production init -backend=false -input=false
terraform -chdir=infrastructure/environments/production validate

# 2. Run Checkov IaC gate with platform policy config
checkov --config-file security/checkov/.checkov.yaml -d infrastructure --output cli

# 3. Scan repository manifests, Dockerfiles, and secrets with Trivy
trivy fs --scanners misconfig,secret --severity CRITICAL,HIGH .

# 4. Scan locally built FastAPI container image before ECR push
trivy image --severity CRITICAL,HIGH --ignore-unfixed mlops-service:0.1.0

# 5. Validate AWS Organizations SCP JSON syntax
jq empty security/scp/deny-unauthorized-regions.json security/scp/deny-public-s3-and-unencrypted.json

# 6. Render multi-region Kustomize overlays and verify PSS/securityContext patches
kubectl kustomize gitops/clusters/mumbai | grep -E "image:|runAsNonRoot|allowPrivilegeEscalation|RuntimeDefault"
kubectl kustomize gitops/clusters/sydney | grep -E "image:|runAsNonRoot|allowPrivilegeEscalation|RuntimeDefault"
```

### 7.2 Kubernetes Admission Verification (Kind / EKS)

```bash
# Apply Kyverno ClusterPolicies (requires Kyverno installed in cluster)
kubectl apply -f security/kyverno/
kubectl get clusterpolicy

# Verify non-compliant pod is rejected by admission control
kubectl apply -f security/kyverno/examples/non-compliant-test-pod.yaml --dry-run=server

# Verify compliant pod is accepted (in namespace with ResourceQuota/ECR policy)
kubectl apply -f security/kyverno/examples/compliant-test-pod.yaml -n mlops-production --dry-run=server
```

### 7.3 Live AWS Verification (Requires Authenticated AWS Session & Deployed Stack)

```bash
# Verify AWS Organizations SCP attachments
aws organizations list-policies --filter SERVICE_CONTROL_POLICY
aws organizations list-targets-for-policy --policy-id <POLICY_ID>

# Verify OIDC provider and GitHub CI/CD trust policy
aws iam list-open-id-connect-providers
aws iam get-role --role-name atlasidp-prod-mumbai-github-cicd-role --query 'Role.AssumeRolePolicyDocument'

# Verify CloudTrail AssumeRoleWithWebIdentity audit events and GuardDuty findings
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=AssumeRoleWithWebIdentity --max-results 10
aws guardduty list-detectors --region ap-south-1
aws securityhub get-findings --region ap-south-1 --max-items 20

# Verify ECR scan findings and S3 public access block
aws ecr describe-image-scan-findings --repository-name atlasidp/platform --image-id imageTag=<TAG> --region ap-south-1
aws s3control get-public-access-block --account-id "$(aws sts get-caller-identity --query Account --output text)"
```
