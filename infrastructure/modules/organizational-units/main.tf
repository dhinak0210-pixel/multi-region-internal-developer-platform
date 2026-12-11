resource "aws_organizations_organizational_unit" "this" {
  for_each = var.organizational_units

  name      = each.value
  parent_id = var.root_id
  tags      = merge(var.tags, { Name = each.value })
}

resource "aws_organizations_account" "this" {
  for_each = var.accounts

  name                       = each.value.name
  email                      = each.value.email
  parent_id                  = aws_organizations_organizational_unit.this[each.value.ou_key].id
  role_name                  = each.value.role_name
  iam_user_access_to_billing = each.value.iam_user_access_to_billing
  close_on_deletion          = false

  tags = merge(var.tags, {
    Name = each.value.name
    OU   = each.value.ou_key
  })
}
