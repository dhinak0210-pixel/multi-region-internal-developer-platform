# S3 Cross-Region Replication Module

Creates a versioned, KMS-encrypted S3 bucket with all four Block Public Access settings enabled and optional asynchronous Cross-Region Replication (CRR) to a secondary DR bucket.

## Key Inputs & Outputs

- Inputs: `bucket_name`, `enable_replication`, `destination_bucket_arn`, `destination_kms_key_arn`, `tags`
- Outputs: `bucket_id`, `bucket_arn`, `bucket_domain_name`, `kms_key_arn`, `replication_role_arn`
