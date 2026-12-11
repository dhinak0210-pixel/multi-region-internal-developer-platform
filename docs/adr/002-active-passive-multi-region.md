# ADR-002: Active-Passive Multi-Region Architecture (ap-south-1 / ap-southeast-2)

## Status
Accepted

## Context
AtlasIDP operates in primary region `ap-south-1` (Mumbai) and standby/DR region `ap-southeast-2` (Sydney) with a tiered recovery posture:
- Enterprise platform ceiling: **RTO < 60 minutes** / **RPO < 15 minutes**
- Platform SLO target: **RTO < 30 minutes** / **RPO < 5 minutes**
- Aurora Global DB drill objective: **RTO < 15 minutes** / **RPO < 1 minute**

We evaluated:
1. **Active-Active Multi-Region**: Both `ap-south-1` and `ap-southeast-2` serve live write traffic simultaneously.
2. **Active-Passive (Warm Standby) Multi-Region**: `ap-south-1` (Mumbai) serves 100% of live traffic; `ap-southeast-2` (Sydney) maintains an independent EKS cluster, cross-region replicated S3/ECR artifacts, and an Aurora Global Database read-only secondary.

## Decision
We chose **Active-Passive (Warm Standby)** with `ap-south-1` (Mumbai) as Primary and `ap-southeast-2` (Sydney) as Secondary, using Route 53 Health Checks + explicit failover/DB promotion automation (`docs/dr-reports/dr-failover.sh`), S3/ECR Cross-Region Replication, and Aurora Global Database.

## Consequences
### Positive
- **Simpler Data Consistency**: Single writer in `ap-south-1` eliminates multi-master write conflicts and distributed locking complexity.
- **Lower Cost**: `ap-southeast-2` runs minimal warm-standby EKS node capacity (`min_size = 1`) rather than full production scale until failover.
- **Controlled Recovery**: Route 53 DNS failover + explicit RDS Global Database promotion (`failover-global-cluster` / `remove-from-global-cluster`) avoid split-brain writes.

### Negative
- **Failover Latency & Manual Promotion Gate**: DNS health checks alone do not complete database failover; DB promotion (`<1m` typical RPO, manual/scripted switchover) and DNS TTL propagation determine true RTO.
- **Periodic DR Drills Required**: Because `ap-southeast-2` does not serve live write traffic daily, scheduled Game Day and Route 53 failover drills are mandatory to catch regional drift.
