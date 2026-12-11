# Amazon ECR Module

Provisions a private Amazon ECR repository with KMS CMK encryption, scan-on-push vulnerability scanning, immutable image tags by default, lifecycle cleanup policies, and optional Cross-Region Replication (`replication_regions`).

## Key Inputs & Outputs

- Inputs: `repository_name`, `image_tag_mutability`, `replication_regions`, `tags`
- Outputs: `repository_arn`, `repository_url`, `repository_name`, `kms_key_arn`
