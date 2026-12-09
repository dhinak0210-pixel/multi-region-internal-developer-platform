# AtlasIDP Disaster Recovery (DR) Drill Report

## 1. Drill Metadata
| Field | Value |
| :--- | :--- |
| **Drill Date** | YYYY-MM-DD |
| **Incident Commander** | `<Name>` |
| **Primary Region** | `us-east-1` |
| **Secondary (DR) Region** | `us-west-2` |
| **Target RTO / RPO** | RTO < 15 minutes / RPO < 1 minute |

## 2. RTO & RPO Formulas
- **RTO (Recovery Time Objective)**:
  $$\text{RTO}_{\text{actual}} = T_{\text{service\_restored\_usw2}} - T_{\text{outage\_detected\_use1}}$$
- **RPO (Recovery Point Objective)**:
  $$\text{RPO}_{\text{actual}} = T_{\text{last\_committed\_tx\_use1}} - T_{\text{latest\_replicated\_tx\_usw2}}$$

## 3. Failover Execution Steps
### A. Route 53 DNS Failover
1. Simulate or trigger failure of `us-east-1` ALB health check.
2. Verify Route 53 health check transitions to `Unhealthy` (3x 30s intervals = ~90s).
3. Confirm DNS resolution for `idp.atlas.internal` shifts to `us-west-2` ALB.

### B. Aurora Global Database Promotion
1. Record `AuroraGlobalDBReplicationLag` prior to failover.
2. Execute `aws rds failover-global-cluster` targeting `atlas-idp-aurora-usw2`.
3. Verify `SELECT pg_is_in_recovery();` returns `f` on `us-west-2`.

## 4. AWS Fault Injection Service (FIS) Experiment Checklist
- [ ] **FIS-01**: Terminate 50% of `workload-ng` EC2 instances in `us-east-1` (verify Karpenter/ASG recovery).
- [ ] **FIS-02**: Inject network blackhole to `us-east-1` ALB to trigger Route 53 failover.
- [ ] **FIS-03**: Force Aurora writer failover in `us-east-1` and measure application reconnect time.
- [ ] **FIS-04**: Verify `us-west-2` EKS cluster scales up and ArgoCD reports `Synced` / `Healthy`.

## 5. Observed Results & Action Items
| Metric | Target | Actual | Status |
| :--- | :--- | :--- | :--- |
| **RTO** | < 15m | `TBD` | Pending |
| **RPO** | < 1m | `TBD` | Pending |

- **Action Items**: *(List any gaps, manual steps, or alert tuning identified during the drill.)*
