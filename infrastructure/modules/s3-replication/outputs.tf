output "bucket_id" {
  description = "ID (name) of the S3 bucket"
  value       = aws_s3_bucket.this.id
}

output "bucket_arn" {
  description = "ARN of the S3 bucket"
  value       = aws_s3_bucket.this.arn
}

output "bucket_domain_name" {
  description = "Domain name of the S3 bucket"
  value       = aws_s3_bucket.this.bucket_domain_name
}

output "kms_key_arn" {
  description = "ARN of the KMS key encrypting objects in the S3 bucket"
  value       = aws_kms_key.s3.arn
}

output "replication_role_arn" {
  description = "ARN of the S3 cross-region replication IAM role (when replication is enabled)"
  value       = try(aws_iam_role.replication[0].arn, null)
}
