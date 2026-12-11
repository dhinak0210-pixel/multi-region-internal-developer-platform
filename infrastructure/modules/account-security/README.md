# Account Security Baseline Module

Enforces per-account and per-region security baselines across AWS member accounts:

- Account-level S3 Block Public Access (`BlockPublicAcls`, `BlockPublicPolicy`, `IgnorePublicAcls`, `RestrictPublicBuckets`).
- Default EBS volume encryption backed by a customer-managed KMS key with annual key rotation.
- CIS-aligned IAM password policy (14+ characters, 90-day rotation, 24-password reuse prevention).
- IAM Access Analyzer (`ACCOUNT` or `ORGANIZATION` scope).
