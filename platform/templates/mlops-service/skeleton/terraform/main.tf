provider "aws" {
  region = var.aws_region

  default_tags {
    tags = local.common_tags
  }
}

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

locals {
  common_tags = {
    Project     = "MultiRegionIDP"
    Service     = var.service_name
    Team        = var.team_name
    Environment = var.environment
    Region      = var.aws_region
    Owner       = var.owner_email
    CostCenter  = var.cost_center
    ManagedBy   = "terraform"
  }
}
{% if values.enable_s3_bucket or values.enable_ecr_repository %}

data "aws_iam_policy_document" "service_kms" {
  statement {
    sid    = "EnableRootAccountPermissions"
    effect = "Allow"

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }

    actions   = ["kms:*"]
    resources = ["*"]
  }
}

resource "aws_kms_key" "service" {
  description             = "${var.service_name}-${var.environment} encryption key"
  deletion_window_in_days = 14
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.service_kms.json
}

resource "aws_kms_alias" "service" {
  name          = "alias/atlasidp-${var.service_name}-${var.environment}"
  target_key_id = aws_kms_key.service.key_id
}
{% endif %}
{% if values.enable_s3_bucket %}

resource "aws_s3_bucket" "artifacts" {
  bucket = "atlasidp-${var.service_name}-${var.environment}-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_ownership_controls" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.service.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  rule {
    id     = "noncurrent-artifact-expiration"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = var.s3_noncurrent_expiration_days
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

data "aws_iam_policy_document" "artifacts_tls" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    resources = [
      aws_s3_bucket.artifacts.arn,
      "${aws_s3_bucket.artifacts.arn}/*"
    ]

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  policy = data.aws_iam_policy_document.artifacts_tls.json

  depends_on = [
    aws_s3_bucket_ownership_controls.artifacts,
    aws_s3_bucket_public_access_block.artifacts
  ]
}
{% endif %}
{% if values.enable_ecr_repository %}

resource "aws_ecr_repository" "service" {
  name                 = "atlasidp/${var.service_name}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.service.arn
  }
}

resource "aws_ecr_lifecycle_policy" "service" {
  repository = aws_ecr_repository.service.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Expire untagged images after 7 days"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 7
        }
        action = {
          type = "expire"
        }
      },
      {
        rulePriority = 2
        description  = "Retain last 20 tagged container images"
        selection = {
          tagStatus     = "tagged"
          tagPrefixList = ["v", "sha-", "prod-"]
          countType     = "imageCountMoreThan"
          countNumber   = 20
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}
{% endif %}
{% if values.enable_iam_role %}

data "aws_iam_policy_document" "workload_assume" {
  dynamic "statement" {
    for_each = var.eks_oidc_provider_arn != "" ? [1] : []
    content {
      sid     = "AllowIRSAFederation"
      effect  = "Allow"
      actions = ["sts:AssumeRoleWithWebIdentity"]

      principals {
        type        = "Federated"
        identifiers = [var.eks_oidc_provider_arn]
      }

      condition {
        test     = "StringEquals"
        variable = "${replace(var.eks_oidc_provider_url, "https://", "")}:sub"
        values   = ["system:serviceaccount:${var.team_name}-${var.environment}:${var.service_name}"]
      }
    }
  }

  dynamic "statement" {
    for_each = var.eks_oidc_provider_arn == "" ? [1] : []
    content {
      sid     = "AllowEKSPodIdentity"
      effect  = "Allow"
      actions = ["sts:AssumeRole", "sts:TagSession"]

      principals {
        type        = "Service"
        identifiers = ["pods.eks.amazonaws.com"]
      }

      condition {
        test     = "StringEquals"
        variable = "aws:SourceAccount"
        values   = [data.aws_caller_identity.current.account_id]
      }
    }
  }
}

resource "aws_iam_role" "workload" {
  name               = "atlasidp-${var.service_name}-${var.environment}-role"
  assume_role_policy = data.aws_iam_policy_document.workload_assume.json
}
{% if values.iam_permission_profile == 'read-only-artifacts' or values.iam_permission_profile == 'read-write-artifacts' %}

{% if values.enable_s3_bucket %}
locals {
  scoped_bucket_arn = aws_s3_bucket.artifacts.arn
}
{% else %}
locals {
  scoped_bucket_arn = var.external_s3_bucket_arn != "" ? var.external_s3_bucket_arn : "arn:aws:s3:::atlasidp-${var.service_name}-${var.environment}-${data.aws_caller_identity.current.account_id}"
}
{% endif %}
{% endif %}

data "aws_iam_policy_document" "workload_permissions" {
{% if values.iam_permission_profile == 'read-only-artifacts' %}
  statement {
    sid       = "ListScopedModelBucket"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [local.scoped_bucket_arn]
  }

  statement {
    sid       = "ReadScopedModelObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${local.scoped_bucket_arn}/*"]
  }
{% elif values.iam_permission_profile == 'read-write-artifacts' %}
  statement {
    sid       = "ListScopedModelBucket"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [local.scoped_bucket_arn]
  }

  statement {
    sid       = "ReadWriteScopedModelObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${local.scoped_bucket_arn}/*"]
  }
{% else %}
  statement {
    sid       = "PublishServiceCustomMetrics"
    effect    = "Allow"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"]

    condition {
      test     = "StringEquals"
      variable = "cloudwatch:namespace"
      values   = ["AtlasIDP/${var.service_name}"]
    }
  }
{% endif %}
{% if values.enable_s3_bucket and values.iam_permission_profile != 'minimal-metrics' %}

  statement {
    sid       = "UseServiceBucketKMS"
    effect    = "Allow"
    actions   = [{% if values.iam_permission_profile == 'read-write-artifacts' %}"kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey", "kms:DescribeKey"{% else %}"kms:Decrypt", "kms:DescribeKey"{% endif %}]
    resources = [aws_kms_key.service.arn]
  }
{% endif %}
}

resource "aws_iam_role_policy" "workload" {
  name   = "atlasidp-${var.service_name}-${{ values.iam_permission_profile }}"
  role   = aws_iam_role.workload.id
  policy = data.aws_iam_policy_document.workload_permissions.json
}
{% endif %}
