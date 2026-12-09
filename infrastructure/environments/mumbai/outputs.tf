output "vpc_id" {
  description = "Mumbai VPC ID"
  value       = module.vpc.vpc_id
}

output "eks_cluster_name" {
  description = "Mumbai EKS cluster name"
  value       = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  description = "Mumbai EKS API endpoint"
  value       = module.eks.cluster_endpoint
}

output "ecr_repository_url" {
  description = "Mumbai ECR repository URL"
  value       = module.ecr.repository_url
}

output "s3_model_artifacts_bucket" {
  description = "Mumbai S3 model artifacts bucket name"
  value       = module.s3_artifacts.bucket_id
}

output "aurora_global_cluster_id" {
  description = "Aurora Global Database cluster identifier"
  value       = module.database.global_cluster_id
}

output "aurora_writer_endpoint" {
  description = "Mumbai Aurora writer endpoint"
  value       = module.database.cluster_endpoint
}

output "aurora_reader_endpoint" {
  description = "Mumbai Aurora reader endpoint"
  value       = module.database.cluster_reader_endpoint
}

output "github_cicd_role_arn" {
  description = "GitHub Actions OIDC CI/CD role ARN"
  value       = module.iam.github_cicd_role_arn
}

output "mlops_service_role_arn" {
  description = "MLOps service IRSA / Pod Identity role ARN"
  value       = module.iam.mlops_service_role_arn
}

output "sns_alerts_topic_arn" {
  description = "Mumbai SNS alerts topic ARN"
  value       = module.monitoring.sns_topic_arn
}
