# AtlasIDP AWS FIS Game Day Results

> **Current Status: `NOT EXECUTED / BLOCKED`**
>
> Live AWS Fault Injection Service (FIS) experiments have **not** been executed yet. No fabricated timestamps, experiment IDs, CloudWatch metrics, or recovery times are recorded below.
>
> **Active Blockers**:
> 1. Account `319698060219` is blocked by parent Organization SCP `p-1gyd30e0` from provisioning infrastructure in primary region `ap-south-1` (Mumbai).
> 2. Dual-region staging EKS + Aurora Global Database infrastructure requires explicit owner budget approval before `terraform apply`.

## Execution Log (Populate Only During Authorized Staging Game Day)

| Scenario | FIS Template Action | Experiment ID | Target ARN | Start UTC | Finish UTC | CloudWatch Stop Alarm State | Observed Impact & Recovery Time | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **FIS-01** Pod Disruption | `aws:eks:pod-delete` | `NOT EXECUTED` | `FROM_TERRAFORM` | `-` | `-` | `-` | Not executed | `NOT EXECUTED` |
| **FIS-02** Nodegroup Failure | `aws:eks:terminate-nodegroup-instances` | `NOT EXECUTED` | `FROM_TERRAFORM` | `-` | `-` | `-` | Not executed | `NOT EXECUTED` |
| **FIS-03** Subnet Connectivity | `aws:network:disrupt-connectivity` (`PT2M`) | `NOT EXECUTED` | `FROM_TERRAFORM` | `-` | `-` | `-` | Not executed | `NOT EXECUTED` |
| **FIS-04** Aurora Cluster Failover | `aws:rds:failover-db-cluster` | `NOT EXECUTED` | `FROM_TERRAFORM` | `-` | `-` | `-` | Not executed | `NOT EXECUTED` |
| **FIS-05** Regional Ingress Blackhole | `aws:network:disrupt-connectivity` (`PT3M`) | `NOT EXECUTED` | `FROM_TERRAFORM` | `-` | `-` | `-` | Not executed | `NOT EXECUTED` |

## Remediation & Findings Log

- Pending initial staging Game Day authorization.
