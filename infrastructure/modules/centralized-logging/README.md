# Centralized Logging Module

Provisions an organization-ready, KMS-encrypted S3 audit log archive in the Security account for AWS CloudTrail, AWS Config, GuardDuty findings exports, and VPC Flow Logs.

## Security Controls

- Customer-managed KMS key with annual rotation enabled.
- All four S3 Block Public Access controls enabled (`BucketOwnerEnforced`).
- Versioning enabled with tiered lifecycle transitions to `STANDARD_IA` / `GLACIER`.
- TLS-only bucket policy (`DenyInsecureTransport`) and optional `aws:SourceOrgID` scoping.
