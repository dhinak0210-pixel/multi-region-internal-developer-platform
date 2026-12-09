# AtlasIDP STRIDE Threat Model

This document defines the STRIDE threat model for **AtlasIDP** (Multi-Region Self-Service Internal Developer Platform on AWS) across `ap-south-1`, `ap-southeast-2`, and `us-east-1`.

## Scope
- **Control Plane & Portal**: Backstage IDP, GitHub Actions CI/CD, OIDC Federation
- **Infrastructure & Governance**: AWS Organizations SCPs, Terraform IaC, Checkov
- **Compute & Runtime**: Amazon EKS (multi-region), Kyverno admission control, ECR
- **Data & Storage**: Amazon S3, RDS/Aurora, KMS CMKs, Secrets Manager

---

## STRIDE Threat Matrix & Mitigations

| Category | Threat ID | Component | Threat Description | Impact | Mitigation Controls | Verification |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Spoofing** | T-S1 | CI/CD & AWS IAM | Compromised or stolen long-lived AWS IAM access keys used to deploy unauthorized infrastructure. | Critical | Eliminate static IAM keys; enforce short-lived GitHub Actions OIDC federation with strict `sub` and `aud` condition claims; require MFA for human SSO. | IAM Access Analyzer, CloudTrail `AssumeRoleWithWebIdentity` audit |
| **Spoofing** | T-S2 | EKS Workloads | Pod impersonates another service's AWS IAM role via shared node instance profile (IMDSv1). | High | Enforce IMDSv2 with `HttpPutResponseHopLimit=1` on all EKS nodes; use IRSA / EKS Pod Identity for per-ServiceAccount least-privilege roles. | Checkov `CKV_AWS_79`, EKS node launch template audit |
| **Tampering** | T-T1 | Container Supply Chain | Attacker pushes a malicious image or overwrites `:latest` tag in a public or unapproved registry. | Critical | Kyverno `restrict-image-registry-and-tag` enforces approved regional ECR registries and blocks `:latest`; ECR immutable tags + image scanning enabled. | Kyverno policy report, ECR scan findings |
| **Tampering** | T-T2 | Kubernetes Runtime | Privileged container or root user escapes container isolation to modify host node or kubelet. | Critical | Kyverno `require-non-root` enforces `runAsNonRoot: true`, `privileged: false`, and `allowPrivilegeEscalation: false`. | Kyverno admission logs, Pod Security Standards |
| **Tampering** | T-T3 | Terraform IaC | Unreviewed or insecure Terraform changes introduce public S3 buckets or unencrypted resources. | High | Checkov PR gate (`security/checkov/.checkov.yaml`) blocks merges on policy violations; branch protection requires peer review. | GitHub Actions Checkov SARIF output |
| **Repudiation** | T-R1 | Multi-Region AWS API | Malicious or accidental actions performed in an unmonitored AWS region without audit trail. | High | SCP `deny-unauthorized-regions.json` restricts workloads to `ap-south-1`, `ap-southeast-2`, `us-east-1`; Organization-wide CloudTrail enabled with KMS encryption and log file validation. | CloudTrail integrity validation, SCP evaluation |
| **Information Disclosure** | T-I1 | Amazon S3 | Sensitive platform artifacts or tenant data exposed via public S3 bucket ACLs/policies or unencrypted uploads. | Critical | SCP `deny-public-s3-and-unencrypted.json` blocks disabling S3 Public Access Block, denies public ACLs, enforces `aws:SecureTransport`, and requires SSE-KMS/AES256 on `PutObject`. | AWS Config `s3-bucket-public-read-prohibited`, SCP |
| **Information Disclosure** | T-I2 | EKS Secrets | Kubernetes Secrets stored unencrypted in etcd or leaked in Git repositories. | High | EKS envelope encryption with AWS KMS CMK; External Secrets Operator syncs from AWS Secrets Manager; secret scanning enabled in GitHub. | Checkov `CKV_AWS_38`, KMS key policy audit |
| **Denial of Service** | T-D1 | EKS Cluster | Runaway or unthrottled pods exhaust node CPU/memory, causing eviction of platform control-plane services. | Medium | Kyverno `require-resource-limits` mandates CPU and memory requests/limits on all containers; Cluster Autoscaler / Karpenter enforces node limits. | Kyverno policy enforcement, Prometheus alerts |
| **Elevation of Privilege** | T-E1 | AWS Organizations | Tenant account attempts to modify organization-level security controls or escalate to management account. | Critical | AWS Organizations SCPs (`deny-unauthorized-regions`, `deny-public-s3-and-unencrypted`) applied at OU level; break-glass role protected by hardware MFA and alerted via CloudWatch. | AWS Organizations SCP audit, Security Hub |
