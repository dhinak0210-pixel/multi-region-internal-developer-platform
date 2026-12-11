resource "aws_organizations_organization" "this" {
  count = var.create_organization ? 1 : 0

  feature_set                   = var.feature_set
  aws_service_access_principals = var.aws_service_access_principals
  enabled_policy_types          = var.enabled_policy_types
}

data "aws_organizations_organization" "existing" {
  count = var.create_organization ? 0 : 1
}

locals {
  organization_id   = var.create_organization ? aws_organizations_organization.this[0].id : data.aws_organizations_organization.existing[0].id
  organization_arn  = var.create_organization ? aws_organizations_organization.this[0].arn : data.aws_organizations_organization.existing[0].arn
  master_account_id = var.create_organization ? aws_organizations_organization.this[0].master_account_id : data.aws_organizations_organization.existing[0].master_account_id
  root_id           = var.create_organization ? aws_organizations_organization.this[0].roots[0].id : data.aws_organizations_organization.existing[0].roots[0].id
}
