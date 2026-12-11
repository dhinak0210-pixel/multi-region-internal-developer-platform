{% if values.enable_s3_bucket %}
output "s3_bucket_id" {
  description = "Name of the model artifacts S3 bucket"
  value       = aws_s3_bucket.artifacts.id
}

output "s3_bucket_arn" {
  description = "ARN of the model artifacts S3 bucket"
  value       = aws_s3_bucket.artifacts.arn
}
{% endif %}
{% if values.enable_ecr_repository %}

output "ecr_repository_url" {
  description = "Private Amazon ECR repository URL"
  value       = aws_ecr_repository.service.repository_url
}

output "ecr_repository_arn" {
  description = "ARN of the Amazon ECR repository"
  value       = aws_ecr_repository.service.arn
}
{% endif %}
{% if values.enable_iam_role %}

output "workload_iam_role_arn" {
  description = "Least-privilege IRSA / Pod Identity IAM role ARN"
  value       = aws_iam_role.workload.arn
}
{% endif %}
{% if values.enable_s3_bucket or values.enable_ecr_repository %}

output "kms_key_arn" {
  description = "Customer-managed KMS key ARN protecting service storage"
  value       = aws_kms_key.service.arn
}
{% endif %}
