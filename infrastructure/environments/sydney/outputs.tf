output "vpc_id" {
  description = "Sydney VPC ID"
  value       = module.vpc.vpc_id
}

output "eks_cluster_name" {
  description = "Sydney EKS cluster name"
  value       = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  description = "Sydney EKS API endpoint"
  value       = module.eks.cluster_endpoint
}

output "ecr_repository_url" {
  description = "Sydney ECR repository URL"
  value       = module.ecr.repository_url
}

output "s3_model_artifacts_bucket" {
  description = "Sydney S3 model artifacts bucket name"
  value       = module.s3_artifacts.bucket_id
}

output "s3_model_artifacts_kms_key_arn" {
  description = "Sydney S3 KMS key ARN (pass to Mumbai dr_s3_kms_key_arn for CRR)"
  value       = module.s3_artifacts.kms_key_arn
}

output "aurora_reader_endpoint" {
  description = "Sydney Aurora secondary reader endpoint"
  value       = module.database.cluster_reader_endpoint
}

output "mlops_service_role_arn" {
  description = "Sydney MLOps service IRSA / Pod Identity role ARN"
  value       = module.iam.mlops_service_role_arn
}

output "sns_alerts_topic_arn" {
  description = "Sydney SNS alerts topic ARN"
  value       = module.monitoring.sns_topic_arn
}
