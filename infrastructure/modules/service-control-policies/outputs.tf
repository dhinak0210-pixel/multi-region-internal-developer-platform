output "policy_ids" {
  description = "Map of SCP policy keys to AWS Organizations Policy IDs"
  value       = { for k, v in aws_organizations_policy.this : k => v.id }
}

output "policy_arns" {
  description = "Map of SCP policy keys to AWS Organizations Policy ARNs"
  value       = { for k, v in aws_organizations_policy.this : k => v.arn }
}

output "policy_contents" {
  description = "Rendered JSON policy documents for local policy validation"
  value       = local.policy_documents
}
