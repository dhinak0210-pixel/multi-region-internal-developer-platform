# Runbook: AWS Region Failure & Multi-Region Failover

## 1. Incident Description
This runbook covers a catastrophic outage in the primary AWS region (`ap-south-1`, Mumbai) requiring failover of AtlasIDP to the passive secondary region (`ap-southeast-2`, Sydney).
- **Platform SLO Targets**: RTO `< 30 minutes` / RPO `< 5 minutes` (Enterprise ceiling: `< 60m` / `< 15m`; internal Aurora drill target: `< 15m` / `< 1m`)

## 2. Detection Method
- **Route 53 Health Checks**: Primary ALB health check in `ap-south-1` fails consecutively (`3 x 30s` intervals).
- **AWS Health Dashboard**: Widespread EC2, EKS, RDS, or networking outage in `ap-south-1`.
- **Synthetic Monitoring**: External uptime probes fail across all `ap-south-1` `/health` endpoints.

## 3. Severity
- **SEV-1 (Critical)**: Full regional outage impacting live traffic.

## 4. Investigation Commands
```bash
# Verify Route 53 health check status
aws route53 get-health-check-status --health-check-id <primary-hc-id>

# Check secondary region EKS cluster readiness in Sydney
aws eks update-kubeconfig --region ap-southeast-2 --name atlasidp-sydney-eks
kubectl get nodes
kubectl get applications -n argocd

# Check Aurora Global Database status in ap-southeast-2
aws rds describe-global-clusters --global-cluster-identifier atlasidp-global-db --region ap-southeast-2
```

## 5. Recovery Steps
1. **Promote Aurora Secondary Cluster in `ap-southeast-2`**:
   > Cross-region Aurora Global Database promotion is an **explicit operator/scripted step** (not automatic multi-writer failover).
   ```bash
   ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
   aws rds failover-global-cluster \
     --global-cluster-identifier atlasidp-global-db \
     --target-db-cluster-identifier "arn:aws:rds:ap-southeast-2:${ACCOUNT_ID}:cluster:atlasidp-aurora-sydney" \
     --region ap-southeast-2
   ```
   *(If `ap-south-1` is completely unreachable and `failover-global-cluster` stalls, use `aws rds remove-from-global-cluster` followed by standalone promotion of `atlasidp-aurora-sydney`, or run [`dr-failover.sh`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/docs/dr-reports/dr-failover.sh).)*
2. **Verify Sydney EKS Workload Capacity & Argo CD Sync**:
   - Confirm warm-standby nodes scale to serve production replicas and Argo CD reports `Synced` / `Healthy`.
3. **Verify Route 53 DNS Failover**:
   - Confirm Route 53 Failover routing shifts `idp.atlasidp.internal` to the `ap-southeast-2` ALB after health check threshold breach and TTL (`60s`) expiry.

## 6. Validation Procedure
- `dig +short idp.atlasidp.internal` resolves to the `ap-southeast-2` ALB IPs.
- `SELECT pg_is_in_recovery();` on `ap-southeast-2` Aurora returns `f` (writer).
- Portal and MLOps `/health` and `/ready` endpoints return `200 OK` from `ap-southeast-2`.

## 7. Escalation
- **Primary**: On-Call Platform SRE + Incident Commander
- **Executive**: Engineering Leadership notification for SEV-1 regional failover.

## 8. Post-Incident Review
- Record timestamps (`T_failure`, `T_detection`, `T_db_promoted`, `T_service_restored`) and compute measured RTO/RPO.
- Document replication lag, DNS cache TTL effects, and any manual intervention required.
