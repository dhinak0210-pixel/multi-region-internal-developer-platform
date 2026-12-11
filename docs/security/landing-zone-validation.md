# AtlasIDP AWS Landing Zone Validation Guide

This document defines the target multi-account Landing Zone layout implemented under `infrastructure/modules/`, the read-only AWS CLI verification commands required to audit live state, and the **current observed verification boundary** for account `319698060219`.

## 1. Target Logical Organization & OU Structure

```text
Root
├── Security OU                  # Account: Security (central CloudTrail, GuardDuty, Security Hub, Config, S3 audit archive)
├── Infrastructure OU            # Account: Shared Services (Backstage, CI/CD OIDC brokers, shared artifact registries)
├── Development OU               # Account: Development
├── Staging OU                   # Account: Staging (multi-region DR validation ap-south-1 + ap-southeast-2)
└── Production OU                # Account: Production
```

Implemented Terraform modules:

- [`infrastructure/modules/organizations/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/organizations/) — adopts existing Organizations or provisions a new Organization with `ALL` features and trusted service principals (`cloudtrail`, `config`, `guardduty`, `securityhub`, `access-analyzer`).
- [`infrastructure/modules/organizational-units/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/organizational-units/) — manages `Security`, `Infrastructure`, `Development`, `Staging`, and `Production` OUs.
- [`infrastructure/modules/service-control-policies/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/service-control-policies/) — creates and attaches SCPs (`deny-unauthorized-regions`, `deny-public-s3-and-unencrypted`, `protect-security-services`, `prevent-root-and-org-escape`).
- [`infrastructure/modules/centralized-logging/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/centralized-logging/) — KMS CMK + encrypted, versioned S3 archive (`BucketOwnerEnforced`, Public Access Block enabled).
- [`infrastructure/modules/cloudtrail/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/cloudtrail/) — multi-region, KMS-encrypted CloudTrail with log validation and encrypted CloudWatch Logs delivery.
- [`infrastructure/modules/guardduty/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/guardduty/) — regional detectors with S3/EKS/EBS/RDS/Lambda protection and optional findings export + org delegated admin.
- [`infrastructure/modules/security-hub/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/security-hub/) — FSBP v1.0.0 & CIS v1.4.0 standards + cross-region aggregator (`ap-south-1` <-> `ap-southeast-2`).
- [`infrastructure/modules/account-security/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/account-security/) — account S3 Block Public Access, default EBS KMS encryption, CIS password policy, and IAM Access Analyzer.

## 2. Current Live AWS Account Status (`NOT EXECUTED / BLOCKED` for Org Governance)

| Control | Local IaC Verification | Live AWS Status (Account `319698060219`) | Evidence / Blocker |
| --- | --- | --- | --- |
| Terraform `fmt` / `validate` / Checkov | Verified locally | N/A | All 8 Landing Zone modules pass local `terraform validate` and Checkov hard-fail checks. |
| Organizations & OUs | Implemented & validated | **BLOCKED (Read-Only Member)** | Observed `describe-organization`: account `319698060219` is a member account of Organization `o-ztyi3a32qf` (`MasterAccountId: 896329383775`), not the management account. |
| SCP Region Restriction (`ap-south-1`, `ap-southeast-2`) | Implemented & validated | **BLOCKED (External SCP `p-1gyd30e0`)** | Observed active parent SCP `p-1gyd30e0` denies `ap-south-1` while allowing `ap-southeast-2`. Updating SCPs requires Management account `896329383775` authorization. |
| Account S3 Block Public Access | Implemented & validated | **NOT APPLIED AT ACCOUNT LEVEL** | Observed `NoSuchPublicAccessBlockConfiguration` on `319698060219` (individual buckets block public access via bucket-level `PublicAccessBlock`, verified via denied `PutBucketAcl`). |
| Org CloudTrail / GuardDuty / Security Hub | Implemented & validated | **NOT EXECUTED** | Requires management-account delegated admin designation (`896329383775` -> Security account) and `ap-south-1` SCP allowance. |

## 3. Read-Only AWS CLI Verification Commands

Run these commands from the Management or Security account after applying the Landing Zone modules:

### 3.1 Organizations & OU Structure
```bash
aws organizations describe-organization --output table
ROOT_ID=$(aws organizations list-roots --query 'Roots[0].Id' --output text)
aws organizations list-organizational-units-for-parent --parent-id "$ROOT_ID" --output table
aws organizations list-accounts --output table
```

### 3.2 SCP Attachments & Simulation
```bash
aws organizations list-policies --filter SERVICE_CONTROL_POLICY --output table
aws organizations list-policies-for-target --target-id "$OU_ID" --filter SERVICE_CONTROL_POLICY --output table

# Negative test 1: Attempt S3 bucket creation in an unauthorized region (expected: ExplicitDeny)
aws s3api create-bucket \
  --bucket "atlasidp-scp-region-test-$(date +%s)" \
  --region us-west-2 \
  --create-bucket-configuration LocationConstraint=us-west-2

# Negative test 2: Attempt public ACL on private bucket (expected: AccessDenied / ExplicitDeny)
aws s3api put-bucket-acl --bucket "$TEST_BUCKET" --acl public-read
```

### 3.3 CloudTrail Verification
```bash
aws cloudtrail describe-trails --include-shadow-trails --region ap-south-1 --output table
aws cloudtrail get-trail-status --name atlasidp-organization-trail --region ap-south-1
```

### 3.4 GuardDuty Verification (Both Approved Regions)
```bash
for region in ap-south-1 ap-southeast-2; do
  echo "=== GuardDuty ($region) ==="
  DETECTOR_ID=$(aws guardduty list-detectors --region "$region" --query 'DetectorIds[0]' --output text)
  aws guardduty get-detector --detector-id "$DETECTOR_ID" --region "$region"
done
```

### 3.5 Security Hub & Cross-Region Aggregation Verification
```bash
aws securityhub describe-hub --region ap-south-1
aws securityhub list-finding-aggregators --region ap-south-1
aws securityhub get-enabled-standards --region ap-south-1 --output table
aws securityhub get-findings --region ap-south-1 \
  --filters '{"RecordState":[{"Value":"ACTIVE","Comparison":"EQUALS"}],"SeverityLabel":[{"Value":"CRITICAL","Comparison":"EQUALS"}]}' \
  --max-items 10
```

### 3.6 Account Security Baseline Verification
```bash
aws s3control get-public-access-block --account-id "$(aws sts get-caller-identity --query Account --output text)"
aws ec2 get-ebs-encryption-by-default --region ap-southeast-2
aws accessanalyzer list-analyzers --region ap-southeast-2 --output table
```
