data "aws_region" "current" {}

locals {
  default_standards = compact([
    var.enable_fsbp_standard ? "arn:aws:securityhub:${data.aws_region.current.name}::standards/aws-foundational-security-best-practices/v/1.0.0" : "",
    var.enable_cis_standard ? "arn:aws:securityhub:${data.aws_region.current.name}::standards/cis-aws-foundations-benchmark/v/1.4.0" : ""
  ])
  all_standards = toset(concat(local.default_standards, var.additional_standard_arns))
}

resource "aws_securityhub_account" "this" {
  enable_default_standards  = false
  control_finding_generator = "SECURITY_CONTROL"
  auto_enable_controls      = true
}

resource "aws_securityhub_standards_subscription" "standards" {
  for_each = local.all_standards

  standards_arn = each.value

  depends_on = [aws_securityhub_account.this]
}

resource "aws_securityhub_finding_aggregator" "this" {
  count = var.enable_finding_aggregator ? 1 : 0

  linking_mode      = var.finding_aggregator_linking_mode
  specified_regions = var.finding_aggregator_linking_mode == "SPECIFIED_REGIONS" ? var.linked_regions : null

  depends_on = [aws_securityhub_account.this]
}

resource "aws_securityhub_organization_admin_account" "security" {
  count = var.delegated_admin_account_id != "" ? 1 : 0

  admin_account_id = var.delegated_admin_account_id

  depends_on = [aws_securityhub_account.this]
}

resource "aws_securityhub_organization_configuration" "org" {
  count = var.delegated_admin_account_id != "" ? 1 : 0

  auto_enable           = var.auto_enable_org_members
  auto_enable_standards = "NONE"

  depends_on = [aws_securityhub_organization_admin_account.security]
}
