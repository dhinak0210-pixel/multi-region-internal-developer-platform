# Runbook: Aurora PostgreSQL / RDS Database Failure

## 1. Incident Description
This runbook covers failures in the Amazon Aurora PostgreSQL Global Database, including:
- Primary writer instance crash, failover, or unresponsiveness in `ap-south-1` (Mumbai).
- Connection pool exhaustion (`FATAL: remaining connection slots are reserved`).
- High replication lag (>5 seconds) between `ap-south-1` primary and `ap-southeast-2` (Sydney) secondary cluster.
- Storage / IOPS saturation or long-running locking queries.

## 2. Detection Method
- **CloudWatch / Prometheus**: `DatabaseConnections` >85% of `max_connections`, `CPUUtilization` >90%, `AuroraGlobalDBReplicationLag` >5000ms.
- **Application Logs**: `FATAL: connection refused`, `PSQLException: The connection attempt failed`, or read-only errors.

## 3. Severity
- **SEV-1 (Critical)**: Primary writer down and intra-region failover failed, or database completely unreachable.
- **SEV-2 (High)**: High replication lag (>5s) or connection saturation causing intermittent errors.

## 4. Investigation Commands
```bash
# Check Aurora cluster and instance status in Mumbai
aws rds describe-db-clusters --db-cluster-identifier atlasidp-aurora-mumbai --region ap-south-1
aws rds describe-db-instances --region ap-south-1 --query 'DBInstances[*].[DBInstanceIdentifier,DBInstanceStatus,AvailabilityZone]'

# Check Global Database replication status
aws rds describe-global-clusters --global-cluster-identifier atlasidp-global-db --region ap-south-1

# Check active connections and locks (via psql from bastion/pod)
psql "$DATABASE_URL" -c "SELECT state, count(*) FROM pg_stat_activity GROUP BY state;"
psql "$DATABASE_URL" -c "SELECT pid, now() - query_start AS duration, query FROM pg_stat_activity WHERE state != 'idle' ORDER BY duration DESC LIMIT 10;"
```

## 5. Recovery Steps
1. **Writer Instance Hung / Unhealthy (Intra-Region)**:
   - Trigger an intra-region failover to the Aurora Reader in another AZ:
     ```bash
     aws rds failover-db-cluster --db-cluster-identifier atlasidp-aurora-mumbai --region ap-south-1
     ```
2. **Connection Pool Exhaustion**:
   - Terminate idle-in-transaction connections:
     ```sql
     SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction' AND now() - state_change > interval '5 minutes';
     ```
   - Restart application pods if they are leaking connections.
3. **Complete Regional DB Loss**:
   - Initiate explicit cross-region promotion of the `ap-southeast-2` secondary cluster as part of [region-failure.md](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/docs/runbooks/region-failure.md).

## 6. Validation Procedure
- Confirm writer instance is `available` and accepting writes (`SELECT pg_is_in_recovery();` returns `f`).
- Confirm `AuroraGlobalDBReplicationLag` is `< 1000ms`.
- Verify Backstage IDP and microservices successfully query the database.

## 7. Escalation
- **Primary**: On-Call Platform SRE
- **Secondary**: Database / Data Engineering Lead
- **External**: AWS Enterprise Support (for Aurora storage/engine-level issues).

## 8. Post-Incident Review
- Review Performance Insights for top SQL queries, connection pool settings, and parameter group tuning.
