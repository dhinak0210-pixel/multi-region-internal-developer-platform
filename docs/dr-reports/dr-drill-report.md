# AtlasIDP Disaster Recovery (DR) Drill Report

> **Live AWS Multi-Region DR Status: `NOT EXECUTED / BLOCKED`**
>
> Local Kind self-healing (`5s`), Argo Rollouts canary rollback (`65s` total / `13s` abort), and `dr-failover.sh --dry-run` (`285s` simulated) have been executed locally (see [`DR_TEST_REPORT.md`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/DR_TEST_REPORT.md)).
> Live AWS multi-region DR failover across `ap-south-1` and `ap-southeast-2` has **not** executed yet because parent Organization SCP `p-1gyd30e0` denies `ap-south-1` on account `319698060219` and paid staging EKS/Aurora infrastructure requires explicit owner budget approval.

## 1. Drill Metadata

| Field | Value |
| :--- | :--- |
| **Live AWS Drill Date** | `NOT EXECUTED` |
| **Incident Commander** | `Pending Staging Authorization` |
| **Primary Region** | `ap-south-1` (Mumbai) |
| **Secondary (DR) Region** | `ap-southeast-2` (Sydney) |
| **Platform Targets** | Enterprise Ceiling: `< 60m` RTO / `< 15m` RPO \| Internal SLO: `< 30m` RTO / `< 5m` RPO \| Aurora Drill Stretch: `< 15m` RTO / `< 1m` RPO |

## 2. RTO & RPO Measurement Formulas

$$\text{RTO}_{\text{actual}} = T_{\text{service\_restored\_ap\_southeast\_2}} - T_{\text{outage\_detected\_ap\_south\_1}}$$

$$\text{RPO}_{\text{actual}} = T_{\text{last\_committed\_tx\_ap\_south\_1}} - T_{\text{latest\_replicated\_tx\_ap\_southeast\_2}}$$

## 3. Planned Controlled Staging DR Procedure

### Test A — Primary Region Application & Route 53 Failover
1. Verify Mumbai (`ap-south-1`) and Sydney (`ap-southeast-2`) ALB/EKS `/health` endpoints return `200 OK`.
2. Execute `FIS-05` (`aws:network:disrupt-connectivity` on Mumbai public ingress subnets) in `staging`.
3. Observe Route 53 health check transition to `Unhealthy` (`3 x 30s`) and DNS resolution shift for `staging.idp.atlasidp.internal`.

### Test B — Aurora Global Database Promotion
1. Record baseline `AuroraGlobalDBReplicationLag` between `atlasidp-staging-mumbai-aurora` and `atlasidp-staging-sydney-aurora`.
2. Execute explicit promotion via `./docs/dr-reports/dr-failover.sh --mode failover` (`aws rds failover-global-cluster` / `remove-from-global-cluster`). *(Cross-region Aurora promotion is scripted/manual, not automatic multi-writer failover.)*
3. Confirm `SELECT pg_is_in_recovery();` returns `f` on Sydney.

### Test C & D — DNS Validation & S3/ECR CRR Replication
1. Upload versioned test model object to `s3_artifacts_primary` in `ap-south-1` and record S3 `ReplicationStatus = COMPLETED` timestamp in `ap-southeast-2`.
2. Verify Sydney pods pull replicated image digest from `ecr_dr` without cross-region dependency on Mumbai.

## 4. Live AWS Staging Scorecard (`NOT EXECUTED / BLOCKED`)

| Metric / Scenario | Ceiling Target | Measured Live Result | Status |
| :--- | :--- | :--- | :--- |
| **Test A — App & Ingress Failover RTO** | `< 60m` | `NOT EXECUTED` | `BLOCKED` |
| **Test B — Aurora Global DB Promotion RTO / RPO** | `< 60m` / `< 15m` | `NOT EXECUTED` | `BLOCKED` |
| **Test C — Route 53 Health Check Failover** | `< 60m` | `NOT EXECUTED` | `BLOCKED` |
| **Test D — S3 Model Artifact CRR Lag RPO** | `< 15m` | `NOT EXECUTED` | `BLOCKED` |
