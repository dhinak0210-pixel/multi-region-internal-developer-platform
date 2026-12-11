# Aurora PostgreSQL Global Database Module

Provisions a KMS-encrypted Aurora PostgreSQL primary cluster or cross-region secondary cluster with CloudWatch log exports and configurable `backup_retention_period`.

## Key Inputs & Outputs

- Inputs: `is_primary`, `enable_global_cluster`, `global_cluster_identifier`, `cluster_identifier`, `vpc_id`, `private_subnet_ids`, `instance_class`, `instance_count`, `tags`
- Outputs: cluster endpoints, identifier, ARN, and KMS key ARN
