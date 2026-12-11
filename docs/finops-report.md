# AtlasIDP FinOps & Cost-Control Report

## 1. Monthly Cost Breakdown (Estimated — Production Dual-Region Reference)

> **Distinction Notice**: All figures below are **estimated** reference costs (from the pricing model prior to deploying full production EKS/Aurora stacks), **NOT** billed Cost Explorer actuals. See [`infrastructure/environments/staging/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/environments/staging/) for the bounded staging cost estimate and always-free Scope A baseline (`~\$1/mo` KMS + `\$2/mo` budget threshold).

| Component | Primary (`ap-south-1` Mumbai) | Secondary (`ap-southeast-2` Sydney Warm Standby) | Monthly Total (Est.) |
| :--- | :--- | :--- | :--- |
| **EKS Control Plane** | \$73 | \$73 | \$146 |
| **EKS Worker Nodes** | \$650 (On-Demand + Spot) | \$180 (Minimal warm standby) | \$830 |
| **Aurora PostgreSQL Global DB** | \$420 (`db.r6g.large` + storage) | \$280 (Read-only secondary) | \$700 |
| **Networking (NAT GW, ALB, Cross-Region Transfer)** | \$210 | \$120 | \$330 |
| **Observability & Storage (CloudWatch, S3/ECR CRR, KMS)** | \$150 | \$50 | \$200 |
| **Total Estimated Monthly Spend** | **\$1,503** | **\$703** | **\$2,206** |

## 2. Mandatory Tagging Schema
All Terraform-provisioned AWS resources **must** include the following tags (enforced via `default_tags` in Terraform and SCP/Config governance):
- `Project`: `MultiRegionIDP`
- `Environment`: `dev` | `staging` | `production`
- `Team`: `<team-name>`
- `Service`: `<service-name>`
- `Region`: `ap-south-1` | `ap-southeast-2`
- `Owner`: `<team-email>`
- `ManagedBy`: `terraform`

## 3. Cost-Control Strategy
1. **Compute Optimization**:
   - Use **EC2 Spot Instances** for stateless worker nodes and minimal `t3.medium` / `db.t4g.medium` sizing in ephemeral staging DR drills.
   - Keep `ap-southeast-2` in **Warm Standby** (`min_size = 1`, scaled up during DR failover).
2. **Storage & Networking**:
   - Enforce S3 Lifecycle policies (`STANDARD_IA` / `GLACIER` and noncurrent expiration) on audit logs, model artifacts, and Terraform state.
   - Run [`scripts/teardown.sh`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/scripts/teardown.sh) after staging DR validation drills to eliminate idle EKS/NAT/Aurora spend.
3. **Budgets & Anomaly Detection**:
   - AWS Budgets configured with alerts at **80%** and **100%** of monthly threshold (currently live on account `319698060219` with a `\$2/mo` guardrail).
