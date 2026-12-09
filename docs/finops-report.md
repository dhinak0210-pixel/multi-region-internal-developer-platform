# AtlasIDP FinOps & Cost-Control Report

## 1. Monthly Cost Breakdown (Estimated)
| Component | Primary (`us-east-1`) | Secondary (`us-west-2` Warm Standby) | Monthly Total (Est.) |
| :--- | :--- | :--- | :--- |
| **EKS Control Plane** | \$73 | \$73 | \$146 |
| **EKS Worker Nodes** | \$650 (On-Demand + Spot) | \$180 (Minimal warm standby) | \$830 |
| **Aurora PostgreSQL Global DB** | \$420 (`db.r6g.large` + storage) | \$280 (Read-only secondary) | \$700 |
| **Networking (NAT GW, ALB, TGW)** | \$210 | \$120 | \$330 |
| **Observability (AMP, AMG, CloudWatch)** | \$150 | \$50 | \$200 |
| **Total Estimated Monthly Spend** | **\$1,503** | **\$703** | **\$2,206** |

## 2. Mandatory Tagging Schema
All Terraform-provisioned AWS resources **must** include the following tags (enforced via `default_tags` in Terraform and AWS Config):
- `Project`: `atlas-idp`
- `Environment`: `prod` | `staging` | `dev`
- `Owner`: `<team-email-or-slack>`
- `CostCenter`: `<cost-center-id>`
- `ManagedBy`: `terraform`

## 3. Cost-Control Strategy
1. **Compute Optimization**:
   - Use **EC2 Spot Instances** for stateless `workload-ng` nodes (up to 70% savings).
   - Use **AWS Graviton (`r6g`/`m6g`)** instances for EKS and Aurora PostgreSQL.
   - Keep `us-west-2` in **Warm Standby** (minimal node count, scaled up only during DR).
2. **Storage & Networking**:
   - Enforce S3 Lifecycle policies (Intelligent-Tiering / Glacier) for logs and Terraform state backups.
   - Use VPC Endpoints (S3, ECR, Secrets Manager) to avoid NAT Gateway data processing charges.
3. **Budgets & Anomaly Detection**:
   - AWS Budgets configured with alerts at **80%** and **100%** of monthly threshold, routed to `#atlas-finops` Slack.
