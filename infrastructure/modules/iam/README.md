# IAM & OIDC Federation Module

Provisions least-privilege GitHub Actions OIDC identity federation (zero static AWS credentials), repo/branch-scoped CI/CD roles, and workload IRSA / EKS Pod Identity roles for MLOps S3 artifact access.

## Key Inputs & Outputs

- Inputs: `github_repositories`, `ecr_repository_arns`, `eks_cluster_arns`, `terraform_state_bucket_arn`, `mlops_namespace`, `mlops_service_account`, `model_artifacts_bucket_arn`, `tags`
- Outputs: `github_oidc_provider_arn`, `github_cicd_role_arn`, `mlops_service_role_arn`, `mlops_pod_identity_association_arn`
