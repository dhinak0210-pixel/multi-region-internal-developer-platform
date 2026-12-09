# ADR-002: Active-Passive Multi-Region Architecture (us-east-1 / us-west-2)

## Status
Accepted

## Context
AtlasIDP must survive a full AWS regional outage with an **RTO < 15 minutes** and **RPO < 1 minute**. We evaluated:
1. **Active-Active Multi-Region**: Both `us-east-1` and `us-west-2` serve live write traffic simultaneously.
2. **Active-Passive (Warm Standby) Multi-Region**: `us-east-1` serves 100% of production traffic; `us-west-2` maintains a warm EKS cluster and an Aurora Global Database read-only secondary.

## Decision
We chose **Active-Passive (Warm Standby)** with `us-east-1` as Primary and `us-west-2` as Secondary, using Route 53 Health Checks for DNS failover and Aurora Global Database for cross-region replication.

## Consequences
### Positive
- **Simpler Data Consistency**: Single writer in `us-east-1` eliminates multi-master write conflicts and distributed locking complexity.
- **Lower Cost**: `us-west-2` runs minimal baseline EKS node capacity (warm standby) rather than full production scale.
- **Meets SLA Targets**: Aurora Global DB achieves <1s typical RPO, and Route 53 + DB promotion achieves <15m RTO.

### Negative
- **Failover Latency**: Regional failover is not instantaneous; it requires DNS TTL propagation and Aurora secondary promotion.
- **Periodic DR Drills Required**: Because `us-west-2` does not serve live write traffic daily, regular Chaos/DR drills are mandatory to prevent configuration drift.
