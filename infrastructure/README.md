# Infrastructure Layer (Terraform)

This directory contains reusable Terraform modules and environment stacks for **MultiRegionIDP / AtlasIDP** across `ap-south-1` (Mumbai primary) and `ap-southeast-2` (Sydney DR).

## Module Layout

| Directory | Purpose | Notes |
| :--- | :--- | :--- |
| [vpc](modules/vpc) | Networking (`networking`) | VPC, public/private subnets across AZs, IGW, NAT Gateway, route tables, and VPC Flow Logs. |
| [eks](modules/eks) | Compute | Amazon EKS cluster, CloudWatch control plane logging, IRSA OIDC provider, and managed node group. |
| [ecr](modules/ecr) | Container Registry | KMS-encrypted immutable ECR repositories with optional cross-region replication. |
| [s3-replication](modules/s3-replication) | S3 Storage (`s3`) | KMS-encrypted, versioned, public-access-blocked S3 buckets with optional Cross-Region Replication (CRR). |
| [database](modules/database) | Aurora Global Database | Aurora PostgreSQL Global Database supporting primary (`is_primary = true`) and secondary DR (`is_primary = false`) clusters with KMS encryption, private subnet group, security group, Enhanced Monitoring, and Performance Insights. |
| [iam](modules/iam) | Identity & Federation | GitHub Actions OIDC provider (`token.actions.githubusercontent.com`) + least-privilege CI/CD role and MLOps service IRSA / EKS Pod Identity role for reading S3 model artifacts. |
| [monitoring](modules/monitoring) | Observability & Failover | KMS-encrypted CloudWatch log groups, SNS alert topic, Aurora metric alarms, AWS Budgets monthly cost alert, and optional Route 53 health checks + primary/secondary failover records. |

> **Note**: Networking and S3 storage live canonically in `modules/vpc` and `modules/s3-replication` (rather than duplicate `modules/networking` or `modules/s3` wrappers). All environments wire directly to `../../modules/vpc` and `../../modules/s3-replication`.

## Environment Stacks

- `infrastructure/environments/mumbai/` — Standalone `ap-south-1` primary regional stack (`is_primary = true` Aurora Global DB, ECR/S3 CRR to `ap-southeast-2`, OIDC CI/CD + MLOps IAM, monitoring & Route 53 failover).
- `infrastructure/environments/sydney/` — Standalone `ap-southeast-2` DR regional stack (`is_primary = false` Aurora secondary linked via `global_cluster_identifier`, warm-standby EKS, MLOps IAM, regional monitoring).
- `infrastructure/environments/dev/` — Cost-optimized single-region `ap-south-1` development environment.
- `infrastructure/environments/staging/` — Pre-production `ap-south-1` staging environment.
- `infrastructure/environments/production/` — Unified multi-region active-passive production stack provisioning both `ap-south-1` (primary) and `ap-southeast-2` (warm-standby DR) via aliased providers.

## Bootstrap Order

1. Provision remote state backend (local state):
   ```bash
   cd platform/terraform/backend-bootstrap
   terraform init && terraform apply
   ```
2. Optional Phase 1 milestone validation bucket:
   ```bash
   cd platform/terraform/phase1-test-bucket
   terraform init && terraform apply
   ```
3. Provision regional or lifecycle environment stacks under `infrastructure/environments/<env>/`:
   ```bash
   cd infrastructure/environments/mumbai
   cp terraform.tfvars.example terraform.tfvars
   terraform init && terraform plan
   ```

## Mandatory FinOps Tags

Every resource carries the mandatory FinOps tag set:
- `Project = "MultiRegionIDP"`
- `Environment`
- `Team`
- `Service`
- `Region`
- `Owner`
- `ManagedBy = "Terraform"`
