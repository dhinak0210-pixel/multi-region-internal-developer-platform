output "primary_vpc_id" {
  description = "Mumbai primary staging VPC ID"
  value       = module.vpc_primary.vpc_id
}

output "dr_vpc_id" {
  description = "Sydney DR staging VPC ID"
  value       = module.vpc_dr.vpc_id
}

output "primary_private_subnet_arns" {
  description = "Mumbai primary private subnet ARNs for FIS network disruption"
  value       = module.vpc_primary.private_subnet_arns
}

output "primary_public_subnet_arns" {
  description = "Mumbai primary public subnet ARNs for FIS ingress blackhole drills"
  value       = module.vpc_primary.public_subnet_arns
}

output "primary_eks_cluster_name" {
  description = "Mumbai staging EKS cluster name"
  value       = module.eks_primary.cluster_name
}

output "primary_eks_cluster_arn" {
  description = "Mumbai staging EKS cluster ARN"
  value       = module.eks_primary.cluster_arn
}

output "primary_eks_nodegroup_arn" {
  description = "Mumbai staging EKS node group ARN"
  value       = module.eks_primary.node_group_arn
}

output "dr_eks_cluster_name" {
  description = "Sydney DR staging EKS cluster name"
  value       = module.eks_dr.cluster_name
}

output "dr_eks_cluster_arn" {
  description = "Sydney DR staging EKS cluster ARN"
  value       = module.eks_dr.cluster_arn
}

output "ecr_primary_repository_url" {
  description = "Mumbai staging ECR repository URL"
  value       = module.ecr_primary.repository_url
}

output "ecr_dr_repository_url" {
  description = "Sydney DR staging ECR repository URL"
  value       = module.ecr_dr.repository_url
}

output "s3_primary_artifacts_bucket" {
  description = "Mumbai staging S3 model artifacts bucket ID"
  value       = module.s3_artifacts_primary.bucket_id
}

output "s3_dr_artifacts_bucket" {
  description = "Sydney DR staging S3 model artifacts bucket ID"
  value       = module.s3_artifacts_dr.bucket_id
}

output "primary_aurora_cluster_arn" {
  description = "Mumbai staging Aurora writer cluster ARN"
  value       = module.database_primary.cluster_arn
}

output "primary_aurora_writer_endpoint" {
  description = "Mumbai staging Aurora writer endpoint"
  value       = module.database_primary.cluster_endpoint
}

output "dr_aurora_cluster_arn" {
  description = "Sydney staging Aurora secondary cluster ARN"
  value       = module.database_dr.cluster_arn
}

output "dr_aurora_reader_endpoint" {
  description = "Sydney staging Aurora reader endpoint"
  value       = module.database_dr.cluster_reader_endpoint
}

output "primary_health_check_id" {
  description = "Primary Route 53 health check ID (when enabled)"
  value       = module.monitoring_primary.primary_health_check_id
}

output "secondary_health_check_id" {
  description = "Secondary Route 53 health check ID (when enabled)"
  value       = module.monitoring_primary.secondary_health_check_id
}

output "fis_role_arn" {
  description = "IAM role ARN assumed by AWS FIS templates"
  value       = module.fis.fis_role_arn
}

output "fis_stop_condition_alarm_arn" {
  description = "CloudWatch alarm ARN halting staging FIS runs on SLO breach"
  value       = module.fis.stop_condition_alarm_arn
}

output "fis_experiment_template_ids" {
  description = "Created AWS FIS experiment template IDs for Game Day execution"
  value       = module.fis.experiment_template_ids
}
