# AtlasIDP Platform Guardrails

AtlasIDP enforces defense-in-depth guardrails across four layers—from self-service portal scaffolding down to AWS Organizations account perimeters—so product and MLOps teams can move fast without bypassing security, reliability, or FinOps controls.

---

## Defense-in-Depth Architecture

| Layer | Enforcement Engine | Stage | Source of Truth |
| :--- | :--- | :--- | :--- |
| **1. Golden Path Templates** | Backstage Scaffolder | Service Creation | `platform/templates/mlops-service/template.yaml` |
| **2. Shift-Left IaC Scanning** | Checkov | Terraform Pull Requests | `security/checkov/.checkov.yaml` |
| **3. Cluster Admission & Supply Chain** | Kyverno + Trivy + K8s Quotas | CI Build & EKS Admission | `security/kyverno/*.yaml` |
| **4. Cloud Account Perimeter** | AWS Organizations SCPs | Runtime AWS API Calls | `security/scp/*.json` |

---

## 1. Backstage Self-Service Guardrails

The Backstage developer portal (`platform/backstage/app-config.yaml`) standardizes service provisioning through curated software templates and catalog ownership rules:

- **Input & Topology Constraints (`platform/templates/mlops-service/template.yaml`)**:
  - `service_name` is validated against `^[a-z0-9-]+$` to ensure valid DNS, ECR, and Kubernetes resource naming.
  - `aws_region` is restricted to approved platform regions (`ap-south-1`, `ap-southeast-2`).
  - `environment` is constrained to `dev`, `staging`, or `production`.
  - `application_type` is constrained to `inference-api` or `batch-scoring`, and `deployment_strategy` to `canary` or `rolling`.
- **Secure-by-Default Skeleton (`platform/templates/mlops-service/skeleton/`)**:
  - **Container Hardening**: `Dockerfile` runs as non-root UID/GID `1000` (`USER 1000:1000`) with no root runtime privileges.
  - **Kubernetes Compliance**: `k8s/deployment.yaml` and `helm/mlops/templates/deployment.yaml` set `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem: true`, `capabilities.drop: ["ALL"]`, `automountServiceAccountToken: false`, CPU/memory requests and limits, and regional AWS ECR image references (never `:latest`).
  - **Namespace Quotas**: `k8s/resourcequota.yaml` caps pod counts, service counts, and aggregate CPU/memory requests and limits per `<team_name>-<environment>` namespace.
  - **CI/CD & OIDC**: `.github/workflows/deploy.yml` forbids static AWS keys by using GitHub Actions OIDC (`aws-actions/configure-aws-credentials@v4`), gates builds with `pytest` and Trivy (`CRITICAL,HIGH`, `exit-code: "1"`), pushes immutable SHA-tagged images to ECR, and enforces manual approval via the GitHub `production` environment before production promotion.
  - **Catalog Ownership (`platform/backstage/catalog-entities.yaml`)**: Every scaffolded service registers a `Component` owned by one of the 10 platform/product `Group` teams (`platform-engineering`, `mlops`, `data-engineering`, `ml-research`, `feature-store`, `sre-reliability`, `cloud-security`, `finops`, `developer-experience`, `inference-runtime`).

---

## 2. Checkov IaC Guardrails (Terraform PR Gate)

Checkov (`security/checkov/.checkov.yaml`) runs against Terraform configurations (`soft-fail: false`) and outputs CLI + SARIF reports. Pull requests fail immediately on any violation of the hard-fail checks:

- **Amazon S3 Data Protection**:
  - `CKV_AWS_19` & `CKV_AWS_145`: S3 buckets must enforce encryption at rest using KMS.
  - `CKV_AWS_20`: Public S3 bucket ACLs are prohibited.
  - `CKV_AWS_21`: S3 bucket versioning must be enabled.
  - `CKV_AWS_53`, `CKV_AWS_54`, `CKV_AWS_55`, `CKV_AWS_56`: All four S3 Public Access Block settings (`block_public_acls`, `block_public_policy`, `ignore_public_acls`, `restrict_public_buckets`) must be enabled.
  - *(Note: `CKV_AWS_144` cross-region replication check is intentionally skipped in `.checkov.yaml` because replication is centrally implemented in `infrastructure/modules/s3-replication/`.)*
- **Amazon EKS Cluster Hardening**:
  - `CKV_AWS_38`: EKS Kubernetes secrets envelope encryption with AWS KMS is mandatory.
  - `CKV_AWS_39`: EKS API server public access must be disabled or strictly restricted.
  - `CKV_AWS_58`: EKS control plane audit/authenticator/controller logs must be enabled.
- **Encryption & Logging Hygiene**:
  - `CKV_AWS_158`: CloudWatch Log Groups must be encrypted with KMS CMKs.
  - `CKV_AWS_7`: Automatic annual KMS key rotation must be enabled.

---

## 3. Kyverno Admission Guardrails (Kubernetes Runtime Gate)

All Amazon EKS clusters enforce three `ClusterPolicy` manifests in `security/kyverno/` with `validationFailureAction: Enforce` and `background: true`:

1. **`require-non-root-and-no-privileged` (`security/kyverno/require-non-root.yaml`)**:
   - Enforces Pod Security Standards (Restricted) across pods, containers, and `initContainers` (excluding `kube-system` and `amazon-guardduty`).
   - Requires `securityContext.runAsNonRoot: true`, `privileged: false`, and `allowPrivilegeEscalation: false`.
2. **`require-resource-limits` (`security/kyverno/require-resource-limits.yaml`)**:
   - Prevents noisy-neighbor resource exhaustion by requiring both `requests` and `limits` for `cpu` and `memory` on every container and `initContainer` (excluding `kube-system`).
3. **`restrict-image-registry-and-tag` (`security/kyverno/restrict-image-registry-and-tag.yaml`)**:
   - `validate-ecr-registry`: Blocks public or arbitrary registries; allows only approved AtlasIDP AWS ECR registries (`*.dkr.ecr.ap-south-1.amazonaws.com/*`, `*.dkr.ecr.ap-southeast-2.amazonaws.com/*`, or `*.dkr.ecr.us-east-1.amazonaws.com/*`).
   - `disallow-latest-tag`: Blocks mutable `:latest` tags and untagged images; requires explicit immutable tags (e.g. Git commit SHA or SemVer) or `@sha256:` digests.

---

## 4. AWS Organizations SCP Guardrails (Account Perimeter)

Service Control Policies in `security/scp/` act as hard preventive boundaries across AWS member accounts that cannot be overridden by local IAM administrators:

1. **Regional Residency (`security/scp/deny-unauthorized-regions.json` — `DenyUnauthorizedRegions`)**:
   - Denies all regional AWS API actions outside `ap-south-1` (Mumbai primary), `ap-southeast-2` (Sydney DR), and `us-east-1` (global control plane services such as IAM/WAF/CloudFront).
   - Exempts global AWS services (`iam:*`, `organizations:*`, `route53:*`, `sts:*`, `cloudfront:*`, `wafv2:*`, `budgets:*`, `ce:*`, `health:*`, `support:*`, etc.) and designated organizational admin/break-glass roles (`OrganizationAccountAccessRole`, `AtlasIDP-BreakGlassAdmin`).
2. **S3 Encryption & Public Access Lock (`security/scp/deny-public-s3-and-unencrypted.json`)**:
   - `DenyDisablingS3PublicAccessBlock`: Denies `PutAccountPublicAccessBlock`, `PutBucketPublicAccessBlock`, and `DeletePublicAccessBlock` (except `AtlasIDP-BreakGlassAdmin`).
   - `DenyPublicS3BucketACLAndPolicy`: Denies `s3:PutBucketAcl` and `s3:PutObjectAcl` with `public-read`, `public-read-write`, or `authenticated-read`.
   - `DenyUnencryptedS3PutObject` & `DenyInvalidS3EncryptionAlgorithm`: Denies `s3:PutObject` unless `s3:x-amz-server-side-encryption` is `AES256` or `aws:kms`.
   - `DenyInsecureS3Transport`: Denies all `s3:*` operations when `aws:SecureTransport` is `false`.

---

## 5. Exception & Break-Glass Governance

- **IaC Exceptions**: Any Checkov suppression requires a documented justification and `cloud-security` approval in the pull request.
- **Cluster Exceptions**: System add-on exemptions are scoped narrowly to `kube-system` or `amazon-guardduty` inside Kyverno policy definitions; tenant workloads do not receive cluster-wide bypasses.
- **Emergency Cloud Access**: `AtlasIDP-BreakGlassAdmin` is protected by hardware MFA and triggers real-time CloudTrail/CloudWatch security alerts (per `docs/threat-model/stride.md` and `docs/runbooks/security-incident.md`).
