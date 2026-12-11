output "securityhub_account_id" {
  description = "AWS Security Hub hub ID / ARN"
  value       = aws_securityhub_account.this.id
}

output "subscribed_standards" {
  description = "Map of Security Hub standard ARNs to subscription IDs"
  value       = { for k, v in aws_securityhub_standards_subscription.standards : k => v.id }
}

output "finding_aggregator_id" {
  description = "ID of the cross-region Security Hub finding aggregator, if enabled"
  value       = try(aws_securityhub_finding_aggregator.this[0].id, null)
}
