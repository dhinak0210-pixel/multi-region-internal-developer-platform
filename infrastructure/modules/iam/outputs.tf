output "github_oidc_provider_arn" {
  description = "ARN of the GitHub Actions OIDC provider"
  value       = local.github_oidc_provider_arn
}

output "github_cicd_role_arn" {
  description = "ARN of the GitHub Actions CI/CD IAM role"
  value       = try(aws_iam_role.github_cicd[0].arn, null)
}

output "github_cicd_role_name" {
  description = "Name of the GitHub Actions CI/CD IAM role"
  value       = try(aws_iam_role.github_cicd[0].name, null)
}

output "mlops_service_role_arn" {
  description = "ARN of the MLOps service IRSA / EKS Pod Identity IAM role"
  value       = aws_iam_role.mlops_service.arn
}

output "mlops_service_role_name" {
  description = "Name of the MLOps service IRSA / EKS Pod Identity IAM role"
  value       = aws_iam_role.mlops_service.name
}

output "mlops_pod_identity_association_arn" {
  description = "ARN of the EKS Pod Identity association for MLOps service (if enabled)"
  value       = try(aws_eks_pod_identity_association.mlops_service[0].association_arn, null)
}
