# AWS Organizations Service Control Policies Module (`infrastructure/modules/service-control-policies`)

Provisions and attaches preventive SCP guardrails across AtlasIDP OUs:
1. `deny_unauthorized_regions` (allows `ap-south-1`, `ap-southeast-2`, and global control plane `us-east-1` with break-glass exclusions)
2. `deny_public_s3_and_unencrypted` (protects S3 Block Public Access, denies public ACLs & HTTP transport, and enforces KMS/EBS/RDS encryption)
3. `protect_security_services` (prevents stopping/deleting CloudTrail, GuardDuty, Security Hub, AWS Config, or EBS default encryption)
4. `prevent_root_and_org_escape` (denies member root user actions and `organizations:LeaveOrganization`)
