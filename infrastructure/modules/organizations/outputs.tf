output "organization_id" {
  description = "AWS Organization ID (o-...)"
  value       = local.organization_id
}

output "organization_arn" {
  description = "ARN of the AWS Organization"
  value       = local.organization_arn
}

output "master_account_id" {
  description = "Management account ID owning the AWS Organization"
  value       = local.master_account_id
}

output "root_id" {
  description = "Root ID (r-...) of the AWS Organization"
  value       = local.root_id
}
