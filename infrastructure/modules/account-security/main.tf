data "aws_caller_identity" "current" {}

resource "aws_s3_account_public_access_block" "this" {
  count = var.enable_s3_account_public_access_block ? 1 : 0

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "ebs_kms" {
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

resource "aws_kms_key" "ebs" {
  count = var.manage_ebs_default_encryption ? 1 : 0

  description             = "${var.name_prefix} default EBS encryption CMK"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.ebs_kms.json

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-ebs-default-kms"
  })
}

resource "aws_kms_alias" "ebs" {
  count = var.manage_ebs_default_encryption ? 1 : 0

  name          = "alias/${var.name_prefix}-ebs-default"
  target_key_id = aws_kms_key.ebs[0].key_id
}

resource "aws_ebs_encryption_by_default" "this" {
  count = var.manage_ebs_default_encryption ? 1 : 0

  enabled = true
}

resource "aws_ebs_default_kms_key" "this" {
  count = var.manage_ebs_default_encryption ? 1 : 0

  key_arn = aws_kms_key.ebs[0].arn

  depends_on = [aws_ebs_encryption_by_default.this]
}

resource "aws_iam_account_password_policy" "this" {
  count = var.manage_password_policy ? 1 : 0

  minimum_password_length        = 14
  require_lowercase_characters   = true
  require_uppercase_characters   = true
  require_numbers                = true
  require_symbols                = true
  allow_users_to_change_password = true
  max_password_age               = 90
  password_reuse_prevention      = 24
}

resource "aws_accessanalyzer_analyzer" "this" {
  count = var.enable_access_analyzer ? 1 : 0

  analyzer_name = "${var.name_prefix}-${lower(var.analyzer_type)}-analyzer"
  type          = var.analyzer_type

  tags = var.tags
}
