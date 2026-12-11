resource "aws_guardduty_detector" "this" {
  enable                       = true
  finding_publishing_frequency = var.finding_publishing_frequency

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-guardduty-detector"
  })
}

resource "aws_guardduty_detector_feature" "features" {
  for_each = toset(var.enabled_features)

  detector_id = aws_guardduty_detector.this.id
  name        = each.value
  status      = "ENABLED"
}

resource "aws_guardduty_publishing_destination" "s3" {
  count = var.findings_destination_arn != "" ? 1 : 0

  detector_id      = aws_guardduty_detector.this.id
  destination_type = "S3"
  destination_arn  = var.findings_destination_arn
  kms_key_arn      = var.kms_key_arn
}

resource "aws_guardduty_organization_admin_account" "security" {
  count = var.delegated_admin_account_id != "" ? 1 : 0

  admin_account_id = var.delegated_admin_account_id
}

resource "aws_guardduty_organization_configuration" "org" {
  count = var.delegated_admin_account_id != "" ? 1 : 0

  detector_id                      = aws_guardduty_detector.this.id
  auto_enable_organization_members = var.auto_enable_organization_members

  depends_on = [aws_guardduty_organization_admin_account.security]
}
