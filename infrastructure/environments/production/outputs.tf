output "primary_vpc_id" {
  description = "Primary (Mumbai) VPC ID"
  value       = module.vpc_primary.vpc_id
}

output "dr_vpc_id" {
  description = "DR (Sydney) VPC ID"
  value       = module.vpc_dr.vpc_id
}

output "primary_eks_cluster_name" {
  description = "Primary (Mumbai) EKS cluster name"
  value       = module.eks_primary.cluster_name
}

output "dr_eks_cluster_name" {
  description = "DR (Sydney) EKS cluster name"
  value       = module.eks_dr.cluster_name
}

output "primary_ecr_repository_url" {
  description = "Primary ECR repository URL"
  value       = module.ecr_primary.repository_url
}

output "dr_ecr_repository_url" {
  description = "DR ECR repository URL"
  value       = module.ecr_dr.repository_url
}

output "primary_s3_model_artifacts_bucket" {
  description = "Primary S3 model artifacts bucket name"
  value       = module.s3_artifacts_primary.bucket_id
}

output "dr_s3_model_artifacts_bucket" {
  description = "DR S3 model artifacts bucket name"
  value       = module.s3_artifacts_dr.bucket_id
}

output "aurora_global_cluster_id" {
  description = "Aurora PostgreSQL Global Database cluster identifier"
  value       = module.database_primary.global_cluster_id
}

output "aurora_primary_writer_endpoint" {
  description = "Primary Aurora writer endpoint"
  value       = module.database_primary.cluster_endpoint
}

output "aurora_dr_reader_endpoint" {
  description = "DR Aurora secondary reader endpoint"
  value       = module.database_dr.cluster_reader_endpoint
}

output "github_cicd_role_arn" {
  description = "Production GitHub Actions OIDC CI/CD role ARN"
  value       = module.iam_primary.github_cicd_role_arn
}

output "primary_mlops_service_role_arn" {
  description = "Primary MLOps service IRSA / Pod Identity role ARN"
  value       = module.iam_primary.mlops_service_role_arn
}

output "dr_mlops_service_role_arn" {
  description = "DR MLOps service IRSA / Pod Identity role ARN"
  value       = module.iam_dr.mlops_service_role_arn
}

output "primary_sns_alerts_topic_arn" {
  description = "Primary SNS alerts topic ARN"
  value       = module.monitoring_primary.sns_topic_arn
}

output "dr_sns_alerts_topic_arn" {
  description = "DR SNS alerts topic ARN"
  value       = module.monitoring_dr.sns_topic_arn
}
