output "vpc_id" {
  description = "Dev VPC ID"
  value       = module.vpc.vpc_id
}

output "eks_cluster_name" {
  description = "Dev EKS cluster name"
  value       = module.eks.cluster_name
}

output "ecr_repository_url" {
  description = "Dev ECR repository URL"
  value       = module.ecr.repository_url
}

output "s3_model_artifacts_bucket" {
  description = "Dev S3 model artifacts bucket name"
  value       = module.s3_artifacts.bucket_id
}

output "aurora_writer_endpoint" {
  description = "Dev Aurora writer endpoint"
  value       = module.database.cluster_endpoint
}

output "github_cicd_role_arn" {
  description = "Dev GitHub Actions OIDC CI/CD role ARN"
  value       = module.iam.github_cicd_role_arn
}

output "mlops_service_role_arn" {
  description = "Dev MLOps service IRSA / Pod Identity role ARN"
  value       = module.iam.mlops_service_role_arn
}

output "sns_alerts_topic_arn" {
  description = "Dev SNS alerts topic ARN"
  value       = module.monitoring.sns_topic_arn
}
