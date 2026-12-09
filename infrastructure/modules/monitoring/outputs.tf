output "kms_key_arn" {
  description = "ARN of the KMS key used for CloudWatch log groups and SNS alerts"
  value       = aws_kms_key.monitoring.arn
}

output "log_group_arns" {
  description = "Map of CloudWatch log group names to ARNs"
  value       = { for k, lg in aws_cloudwatch_log_group.this : k => lg.arn }
}

output "sns_topic_arn" {
  description = "ARN of the SNS alerts topic"
  value       = aws_sns_topic.alerts.arn
}

output "budget_id" {
  description = "ID of the AWS Budgets monthly cost alert (if enabled)"
  value       = try(aws_budgets_budget.monthly[0].id, null)
}

output "primary_health_check_id" {
  description = "ID of the primary Route 53 health check (if failover is enabled)"
  value       = try(aws_route53_health_check.primary[0].id, null)
}

output "secondary_health_check_id" {
  description = "ID of the secondary Route 53 health check (if failover is enabled)"
  value       = try(aws_route53_health_check.secondary[0].id, null)
}
