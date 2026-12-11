output "fis_role_arn" {
  description = "IAM role ARN assumed by AWS Fault Injection Service"
  value       = aws_iam_role.fis.arn
}

output "stop_condition_alarm_arn" {
  description = "CloudWatch alarm ARN acting as automatic FIS experiment abort guardrail"
  value       = aws_cloudwatch_metric_alarm.slo_stop_condition.arn
}

output "log_group_arn" {
  description = "KMS-encrypted CloudWatch Log Group ARN capturing FIS experiment execution logs"
  value       = aws_cloudwatch_log_group.fis.arn
}

output "experiment_template_ids" {
  description = "Map of AWS FIS scenario names to created experiment template IDs (null if disabled)"
  value = {
    eks_workload_disruption = try(aws_fis_experiment_template.eks_workload_disruption[0].id, null)
    eks_node_failure        = try(aws_fis_experiment_template.eks_node_failure[0].id, null)
    network_disruption      = try(aws_fis_experiment_template.network_disruption[0].id, null)
    aurora_failover         = try(aws_fis_experiment_template.aurora_failover[0].id, null)
    regional_blackhole      = try(aws_fis_experiment_template.regional_blackhole[0].id, null)
  }
}
