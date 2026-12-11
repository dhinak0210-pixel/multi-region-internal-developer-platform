locals {
  policy_documents = {
    deny_unauthorized_regions = jsonencode({
      Version = "2012-10-17"
      Statement = [
        {
          Sid    = "DenyUnauthorizedRegions"
          Effect = "Deny"
          NotAction = [
            "account:*",
            "budgets:*",
            "ce:*",
            "cloudfront:*",
            "cur:*",
            "globalaccelerator:*",
            "health:*",
            "iam:*",
            "organizations:*",
            "pricing:*",
            "route53:*",
            "route53domains:*",
            "s3:GetAccountPublicAccessBlock",
            "s3:ListAllMyBuckets",
            "securityhub:DescribeHub",
            "shield:*",
            "sts:*",
            "support:*",
            "trustedadvisor:*",
            "waf:*",
            "wafv2:*"
          ]
          Resource = "*"
          Condition = {
            StringNotEquals = {
              "aws:RequestedRegion" = var.allowed_regions
            }
            ArnNotLike = {
              "aws:PrincipalArn" = var.exempt_principal_arns
            }
          }
        }
      ]
    })

    deny_public_s3_and_unencrypted = jsonencode({
      Version = "2012-10-17"
      Statement = [
        {
          Sid    = "DenyDeletingS3PublicAccessBlock"
          Effect = "Deny"
          Action = [
            "s3:DeletePublicAccessBlock",
            "s3:DeleteAccountPublicAccessBlock"
          ]
          Resource = "*"
          Condition = {
            ArnNotLike = {
              "aws:PrincipalArn" = var.exempt_principal_arns
            }
          }
        },
        {
          Sid    = "RestrictS3AccountPublicAccessBlockChanges"
          Effect = "Deny"
          Action = [
            "s3:PutAccountPublicAccessBlock"
          ]
          Resource = "*"
          Condition = {
            ArnNotLike = {
              "aws:PrincipalArn" = var.s3_public_access_block_admin_arns
            }
          }
        },
        {
          Sid    = "DenyPublicS3ACLs"
          Effect = "Deny"
          Action = [
            "s3:PutBucketAcl",
            "s3:PutObjectAcl"
          ]
          Resource = "*"
          Condition = {
            StringEquals = {
              "s3:x-amz-acl" = [
                "public-read",
                "public-read-write",
                "authenticated-read"
              ]
            }
          }
        },
        {
          Sid      = "DenyInvalidS3EncryptionAlgorithm"
          Effect   = "Deny"
          Action   = "s3:PutObject"
          Resource = "*"
          Condition = {
            "Null" = {
              "s3:x-amz-server-side-encryption" = "false"
            }
            StringNotEquals = {
              "s3:x-amz-server-side-encryption" = ["AES256", "aws:kms"]
            }
          }
        },
        {
          Sid      = "DenyInsecureS3Transport"
          Effect   = "Deny"
          Action   = "s3:*"
          Resource = "*"
          Condition = {
            Bool = {
              "aws:SecureTransport" = "false"
            }
          }
        },
        {
          Sid      = "DenyUnencryptedEBSVolumes"
          Effect   = "Deny"
          Action   = "ec2:CreateVolume"
          Resource = "*"
          Condition = {
            Bool = {
              "ec2:Encrypted" = "false"
            }
          }
        },
        {
          Sid    = "DenyUnencryptedRDSStorage"
          Effect = "Deny"
          Action = [
            "rds:CreateDBInstance",
            "rds:CreateDBCluster"
          ]
          Resource = "*"
          Condition = {
            Bool = {
              "rds:StorageEncrypted" = "false"
            }
          }
        }
      ]
    })

    protect_security_services = jsonencode({
      Version = "2012-10-17"
      Statement = [
        {
          Sid    = "ProtectSecurityAndAuditServices"
          Effect = "Deny"
          Action = [
            "cloudtrail:DeleteTrail",
            "cloudtrail:StopLogging",
            "cloudtrail:UpdateTrail",
            "config:DeleteConfigRule",
            "config:DeleteConfigurationRecorder",
            "config:DeleteDeliveryChannel",
            "config:StopConfigurationRecorder",
            "ec2:DisableEbsEncryptionByDefault",
            "guardduty:DeleteDetector",
            "guardduty:DisassociateFromAdministratorAccount",
            "guardduty:DisassociateFromMasterAccount",
            "guardduty:StopMonitoringMembers",
            "securityhub:DeleteInvitations",
            "securityhub:DisableImportFindingsForProduct",
            "securityhub:DisableSecurityHub",
            "securityhub:DisassociateFromAdministratorAccount"
          ]
          Resource = "*"
          Condition = {
            ArnNotLike = {
              "aws:PrincipalArn" = var.exempt_principal_arns
            }
          }
        }
      ]
    })

    prevent_root_and_org_escape = jsonencode({
      Version = "2012-10-17"
      Statement = [
        {
          Sid      = "DenyRootUserActions"
          Effect   = "Deny"
          Action   = "*"
          Resource = "*"
          Condition = {
            StringLike = {
              "aws:PrincipalArn" = ["arn:aws:iam::*:root"]
            }
          }
        },
        {
          Sid      = "DenyLeavingOrganization"
          Effect   = "Deny"
          Action   = ["organizations:LeaveOrganization"]
          Resource = "*"
          Condition = {
            ArnNotLike = {
              "aws:PrincipalArn" = var.exempt_principal_arns
            }
          }
        }
      ]
    })
  }

  policy_descriptions = {
    deny_unauthorized_regions      = "Restrict regional AWS API usage to approved AtlasIDP regions with global service and break-glass exceptions"
    deny_public_s3_and_unencrypted = "Block public S3 access, insecure HTTP transport, and unencrypted S3/EBS/RDS provisioning"
    protect_security_services      = "Prevent disabling CloudTrail, GuardDuty, Security Hub, AWS Config, or EBS default encryption"
    prevent_root_and_org_escape    = "Deny member root user usage and prevent accounts from leaving the AWS Organization"
  }
}

resource "aws_organizations_policy" "this" {
  for_each = local.policy_documents

  name        = "${var.name_prefix}-${replace(each.key, "_", "-")}"
  description = local.policy_descriptions[each.key]
  type        = "SERVICE_CONTROL_POLICY"
  content     = each.value

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-${replace(each.key, "_", "-")}"
  })
}

resource "aws_organizations_policy_attachment" "this" {
  for_each = var.policy_attachments

  policy_id = aws_organizations_policy.this[each.value.policy_key].id
  target_id = each.value.target_id
}
