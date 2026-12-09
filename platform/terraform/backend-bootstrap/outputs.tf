output "state_bucket_id" {
  description = "Name of the Terraform remote state S3 bucket"
  value       = aws_s3_bucket.terraform_state.id
}

output "state_bucket_arn" {
  description = "ARN of the Terraform remote state S3 bucket"
  value       = aws_s3_bucket.terraform_state.arn
}

output "state_kms_key_arn" {
  description = "ARN of the KMS CMK encrypting Terraform state and DynamoDB locks"
  value       = aws_kms_key.state.arn
}

output "lock_table_name" {
  description = "Name of the DynamoDB state lock table"
  value       = aws_dynamodb_table.terraform_locks.name
}

output "lock_table_arn" {
  description = "ARN of the DynamoDB state lock table"
  value       = aws_dynamodb_table.terraform_locks.arn
}

output "account_id" {
  description = "AWS Account ID where the remote state backend is provisioned"
  value       = data.aws_caller_identity.current.account_id
}
