# AtlasIDP Dual-Region Staging & DR Drill Stack (`ap-south-1` + `ap-southeast-2`)

Bounded non-production environment wiring together VPCs, private EKS clusters (`t3.medium`), ECR CRR, S3 CRR, Aurora PostgreSQL Global Database, optional Route 53 failover health checks, and AWS FIS chaos templates (`infrastructure/modules/fis`).

## Estimated Cost (Prior to Deployment — Do Not Leave Idle)

| Resource | Configuration | Estimated 4-Hr Drill Cost | Estimated Monthly 24/7 Cost |
| :--- | :--- | :--- | :--- |
| EKS Control Planes (2x) | Mumbai + Sydney | ~\$0.80 | ~\$146.00 |
| EKS Nodes (3x `t3.medium`) | 2x Mumbai + 1x Sydney | ~\$0.55 | ~\$90.00 |
| NAT Gateways (2x) | 1 per region | ~\$0.40 | ~\$65.00 |
| Aurora Global DB (2x `db.r6g.large`) | 1 writer + 1 reader | ~\$2.10 | ~\$380.00 |
| KMS / S3 / ECR / CloudWatch / FIS | Drill traffic | ~\$0.15 | ~\$20.00 |
| **Estimated Total** | **Dual-region staging drill** | **~\$4.00 / 4-hr drill** | **~\$701.00 / month** |

> **Cost Guardrail**: Always tear down immediately after completing staging DR/FIS verification using [`scripts/teardown.sh`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/scripts/teardown.sh).

## Quick Validation (Zero Cloud Cost)

```bash
cp terraform.tfvars.example terraform.tfvars
terraform init -backend=false
terraform fmt -check
terraform validate
```
