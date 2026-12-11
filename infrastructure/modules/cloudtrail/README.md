# CloudTrail Module

Deploys a multi-region, KMS-encrypted CloudTrail trail with log file integrity validation, CloudTrail Insights, S3 data events, and encrypted CloudWatch Logs streaming.

## Features

- `is_multi_region_trail = true` and `include_global_service_events = true`.
- Log file digest validation (`enable_log_file_validation = true`).
- Optional `is_organization_trail = true` when applied from the Organizations management or delegated admin account.
- Least-privilege CloudWatch Logs delivery role scoped strictly to the created log group.
