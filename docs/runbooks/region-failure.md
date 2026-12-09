# Runbook: AWS Region Failure & Multi-Region Failover

## 1. Incident Description
This runbook covers a catastrophic outage in the primary AWS region (`us-east-1`) requiring full failover of AtlasIDP to the passive secondary region (`us-west-2`).
- **Target RTO**: < 15 minutes
- **Target RPO**: < 1 minute (Aurora Global Database async replication)

## 2. Detection Method
- **Route 53 Health Checks**: Primary ALB health check in `us-east-1` fails consecutively (3x 30s intervals).
- **AWS Health Dashboard**: Widespread EC2, EKS, RDS, or networking outage in `us-east-1`.
- **Synthetic Monitoring**: External uptime probes fail across all `us-east-1` endpoints.

## 3. Severity
- **SEV-1 (Critical)**: Full regional outage impacting all production traffic.

## 4. Investigation Commands
```bash
# Verify Route 53 health check status
aws route53 get-health-check-status --health-check-id <primary-hc-id>

# Check secondary region EKS cluster readiness
aws eks update-kubeconfig --region us-west-2 --name atlas-idp-prod-usw2
kubectl get nodes
kubectl get applications -n argocd

# Check Aurora Global Database status in us-west-2
aws rds describe-global-clusters --global-cluster-identifier atlas-idp-global-db --region us-west-2
```

## 5. Recovery Steps
1. **Promote Aurora Secondary Cluster in `us-west-2`**:
   ```bash
   aws rds failover-global-cluster \
     --global-cluster-identifier atlas-idp-global-db \
     --target-db-cluster-identifier arn:aws:rds:us-west-2:<ACCOUNT_ID>:cluster:atlas-idp-aurora-usw2 \
     --region us-west-2
   ```
   *(If `us-east-1` is completely unreachable and `failover-global-cluster` hangs, use `remove-from-global-cluster` to detach and promote `us-west-2` to standalone writer.)*
2. **Scale Up Secondary EKS Workloads**:
   - Ensure `workload-ng` in `us-west-2` has sufficient capacity and ArgoCD applications are synced.
3. **Verify Route 53 DNS Failover**:
   - Route 53 Failover routing policy automatically shifts traffic to the `us-west-2` ALB when `us-east-1` health checks fail.
   - If manual override is required, update the Route 53 record weight/health check or point the primary CNAME/ALIAS to `us-west-2` ALB.

## 6. Validation Procedure
- `dig +short idp.atlas.internal` resolves to the `us-west-2` ALB IPs.
- `SELECT pg_is_in_recovery();` on `us-west-2` Aurora returns `f` (writer).
- Backstage IDP and all core microservices return `200 OK` from `us-west-2`.

## 7. Escalation
- **Primary**: On-Call Platform SRE + Incident Commander
- **Executive**: VP of Engineering / CTO notification for SEV-1 regional failover.

## 8. Post-Incident Review
- Measure actual RTO and RPO against targets (<15m RTO, <1m RPO).
- Document any manual interventions required during DNS or DB promotion and automate them.
