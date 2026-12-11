# AWS Fault Injection Service (FIS) Game Day Module

Provisions least-privilege FIS execution IAM roles, KMS-encrypted execution logs, a CloudWatch SLO stop-condition alarm, and environment-gated (`dev`/`staging` only) experiment templates backed strictly by real Terraform resource ARNs:

1. `eks_workload_disruption` (`aws:eks:pod-delete`)
2. `eks_node_failure` (`aws:eks:terminate-nodegroup-instances`)
3. `network_disruption` (`aws:network:disrupt-connectivity` across private subnets)
4. `aurora_failover` (`aws:rds:failover-db-cluster`)
5. `regional_blackhole` (`aws:network:disrupt-connectivity` across public ingress subnets)
