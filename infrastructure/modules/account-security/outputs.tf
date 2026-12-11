output "s3_public_access_block_id" {
  description = "Account ID where S3 Block Public Access is enforced"
  value       = try(aws_s3_account_public_access_block.this[0].id, null)
}

output "ebs_default_kms_key_arn" {
  description = "KMS key ARN configured as the account default EBS encryption key"
  value       = try(aws_kms_key.ebs[0].arn, null)
}

output "access_analyzer_arn" {
  description = "ARN of the IAM Access Analyzer"
  value       = try(aws_accessanalyzer_analyzer.this[0].arn, null)
}
