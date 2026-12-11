output "trail_id" {
  description = "CloudTrail trail name/ID"
  value       = aws_cloudtrail.this.id
}

output "trail_arn" {
  description = "ARN of the CloudTrail trail"
  value       = aws_cloudtrail.this.arn
}

output "cloudwatch_log_group_arn" {
  description = "ARN of the KMS-encrypted CloudWatch Log Group receiving CloudTrail events"
  value       = aws_cloudwatch_log_group.cloudtrail.arn
}

output "cloudwatch_role_arn" {
  description = "IAM role ARN assumed by CloudTrail to stream logs to CloudWatch"
  value       = aws_iam_role.cloudtrail_cw.arn
}
