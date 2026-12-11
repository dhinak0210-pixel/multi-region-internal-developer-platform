# AtlasIDP Live Disaster Recovery Evidence Ledger

> **Verification Status: `NOT EXECUTED / BLOCKED` (Live Multi-Region AWS Tests)**
>
> Local Kind (`v1.31.2`), Argo Rollouts, Kyverno admission, `dr-failover.sh --dry-run`, Terraform validation, Checkov, and the live Always-Free Lambda portal (`ap-southeast-2`) are verified. Live multi-region AWS failover and Game Day staging evidence below remain **`NOT EXECUTED`** until blockers are lifted and paid staging infrastructure is approved.

## 1. Current Blockers Preventing Live Multi-Region DR Execution

1. **SCP Region Restriction (`p-1gyd30e0`)**: Observed live AWS check on account `319698060219` confirmed member status in Organization `o-ztyi3a32qf` (`MasterAccountId: 896329383775`), where active SCP denies `ap-south-1` operations.
2. **Staging Cost Approval**: Dual-region staging EKS + Aurora Global Database incurs estimated `~\$4.00` per 4-hour drill (`~\$701/mo` if left un-destroyed) and requires explicit budget approval beyond the current `\$2/mo` guardrail.

## 2. Live Evidence Capture Checklist (Redacted Only — Populate Post-Approval)

| Evidence Item | Capture Command | Redaction Requirement | Status |
| :--- | :--- | :--- | :--- |
| Staging Terraform Plan & Apply | `terraform -chdir=infrastructure/environments/staging plan` / `apply` | Mask account ID (`****XXXX`) and DB credentials | `NOT EXECUTED` |
| Mumbai & Sydney EKS Status | `kubectl get nodes,pods -A` (both contexts) | Mask cluster API server hostnames if private | `NOT EXECUTED` |
| Aurora Global DB Replication & Promotion | `aws rds describe-global-clusters` / `dr-failover.sh` | Mask master password secret ARNs | `NOT EXECUTED` |
| Route 53 Health Check & DNS Shift | `aws route53 get-health-check-status` + `dig +short` | Mask private hosted zone IDs | `NOT EXECUTED` |
| S3 CRR Latency Evidence | `aws s3api head-object` on primary + replica | Mask bucket account suffix | `NOT EXECUTED` |
| AWS FIS Experiment Summary | `aws fis get-experiment --id "$EXP_ID"` | Mask IAM role account ID | `NOT EXECUTED` |
| Staging Teardown Verification | `./scripts/teardown.sh -e staging --execute` | Save generated `teardown-staging-*-redacted.md` | `NOT EXECUTED` |
