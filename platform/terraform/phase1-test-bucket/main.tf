terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = local.tags
  }
}

data "aws_caller_identity" "current" {}

variable "aws_region" {
  description = "AWS region for the Phase 1 milestone test S3 bucket"
  type        = string
  default     = "ap-south-1"
}

variable "bucket_name" {
  description = "Optional custom S3 bucket name; defaults to atlasidp-phase1-test-<account_id>"
  type        = string
  default     = ""
}

variable "environment" {
  description = "FinOps Environment tag value"
  type        = string
  default     = "dev"
}

variable "team" {
  description = "FinOps Team tag value"
  type        = string
  default     = "platform-engineering"
}

variable "service" {
  description = "FinOps Service tag value"
  type        = string
  default     = "phase1-milestone-validation"
}

variable "owner" {
  description = "FinOps Owner tag value"
  type        = string
  default     = "platform-sre@atlasidp.internal"
}

locals {
  resolved_bucket_name = var.bucket_name != "" ? var.bucket_name : "atlasidp-phase1-test-${data.aws_caller_identity.current.account_id}"

  tags = {
    Project     = "MultiRegionIDP"
    Environment = var.environment
    Team        = var.team
    Service     = var.service
    Region      = var.aws_region
    Owner       = var.owner
    ManagedBy   = "Terraform"
  }
}

resource "aws_kms_key" "phase1" {
  description             = "KMS CMK for Phase 1 milestone test S3 bucket"
  deletion_window_in_days = 7
  enable_key_rotation     = true

  tags = merge(local.tags, {
    Name = "${local.resolved_bucket_name}-kms"
  })
}

resource "aws_s3_bucket" "phase1_test" {
  bucket = local.resolved_bucket_name

  tags = merge(local.tags, {
    Name = local.resolved_bucket_name
  })
}

resource "aws_s3_bucket_versioning" "phase1_test" {
  bucket = aws_s3_bucket.phase1_test.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "phase1_test" {
  bucket = aws_s3_bucket.phase1_test.id

  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.phase1.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "phase1_test" {
  bucket = aws_s3_bucket.phase1_test.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "phase1_test" {
  bucket = aws_s3_bucket.phase1_test.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

data "aws_iam_policy_document" "phase1_bucket_policy" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    resources = [
      aws_s3_bucket.phase1_test.arn,
      "${aws_s3_bucket.phase1_test.arn}/*"
    ]

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "phase1_test" {
  bucket = aws_s3_bucket.phase1_test.id
  policy = data.aws_iam_policy_document.phase1_bucket_policy.json

  depends_on = [aws_s3_bucket_public_access_block.phase1_test]
}

output "bucket_id" {
  description = "Name of the Phase 1 milestone test S3 bucket"
  value       = aws_s3_bucket.phase1_test.id
}

output "bucket_arn" {
  description = "ARN of the Phase 1 milestone test S3 bucket"
  value       = aws_s3_bucket.phase1_test.arn
}

output "kms_key_arn" {
  description = "ARN of the KMS key encrypting the Phase 1 test bucket"
  value       = aws_kms_key.phase1.arn
}
