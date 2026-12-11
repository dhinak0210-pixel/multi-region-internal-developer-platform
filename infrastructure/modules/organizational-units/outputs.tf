output "ou_ids" {
  description = "Map of logical OU keys to AWS Organizations OU IDs"
  value       = { for k, v in aws_organizations_organizational_unit.this : k => v.id }
}

output "ou_arns" {
  description = "Map of logical OU keys to AWS Organizations OU ARNs"
  value       = { for k, v in aws_organizations_organizational_unit.this : k => v.arn }
}

output "account_ids" {
  description = "Map of account keys to created AWS Account IDs"
  value       = { for k, v in aws_organizations_account.this : k => v.id }
}
