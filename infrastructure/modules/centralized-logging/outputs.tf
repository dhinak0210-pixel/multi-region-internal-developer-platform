output "bucket_id" {
  description = "Name (ID) of the centralized security log S3 bucket"
  value       = aws_s3_bucket.logs.id
}

output "bucket_arn" {
  description = "ARN of the centralized security log S3 bucket"
  value       = aws_s3_bucket.logs.arn
}

output "kms_key_id" {
  description = "ID of the KMS CMK encrypting centralized logs"
  value       = aws_kms_key.logging.key_id
}

output "kms_key_arn" {
  description = "ARN of the KMS CMK encrypting centralized logs"
  value       = aws_kms_key.logging.arn
}
