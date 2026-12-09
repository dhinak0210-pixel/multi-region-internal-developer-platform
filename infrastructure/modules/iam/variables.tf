variable "name_prefix" {
  description = "Prefix for IAM roles, policies, and OIDC resources"
  type        = string
}

variable "create_github_oidc_provider" {
  description = "Whether to create the account-wide GitHub Actions OIDC provider (enable in primary/root stack only)"
  type        = bool
  default     = true
}

variable "existing_github_oidc_provider_arn" {
  description = "Existing GitHub Actions OIDC provider ARN when create_github_oidc_provider is false"
  type        = string
  default     = ""
}

variable "github_oidc_thumbprints" {
  description = "TLS thumbprints for token.actions.githubusercontent.com"
  type        = list(string)
  default = [
    "6938fd4d98bab03faadb97b34396831e3780aea1",
    "1c58a3a8518e8759bf075b76b750d4f2df264fcd"
  ]
}

variable "create_github_cicd_role" {
  description = "Whether to create the GitHub Actions CI/CD IAM role"
  type        = bool
  default     = true
}

variable "github_repositories" {
  description = "GitHub repositories (owner/repo) allowed to assume the CI/CD role"
  type        = list(string)
  default     = ["atlasidp/atlasidp", "atlasidp/platform-gitops"]
}

variable "github_allowed_refs" {
  description = "GitHub OIDC sub suffixes permitted for each repository (ignored if github_allowed_subjects is non-empty)"
  type        = list(string)
  default = [
    "ref:refs/heads/main",
    "environment:dev",
    "environment:staging",
    "environment:production",
    "pull_request"
  ]
}

variable "github_allowed_subjects" {
  description = "Explicit list of GitHub OIDC sub claim patterns; overrides github_repositories + github_allowed_refs when set"
  type        = list(string)
  default     = []
}

variable "ecr_repository_arns" {
  description = "ECR repository ARNs that the CI/CD role can push to"
  type        = list(string)
  default     = []
}

variable "ecr_kms_key_arns" {
  description = "KMS key ARNs encrypting ECR repositories"
  type        = list(string)
  default     = []
}

variable "eks_cluster_name" {
  description = "EKS cluster name for CI/CD describe permissions and Pod Identity associations"
  type        = string
  default     = ""
}

variable "eks_cluster_arns" {
  description = "Explicit list of EKS cluster ARNs that the CI/CD role can describe"
  type        = list(string)
  default     = []
}

variable "terraform_state_bucket_name" {
  description = "S3 bucket name for Terraform remote state"
  type        = string
  default     = "atlasidp-terraform-state-ap-south-1"
}

variable "terraform_state_bucket_arn" {
  description = "Optional explicit ARN for the Terraform remote state S3 bucket"
  type        = string
  default     = ""
}

variable "terraform_state_kms_key_arn" {
  description = "Optional KMS key ARN encrypting the Terraform remote state S3 bucket"
  type        = string
  default     = ""
}

variable "terraform_state_region" {
  description = "AWS region hosting the Terraform state bucket and DynamoDB lock table"
  type        = string
  default     = "ap-south-1"
}

variable "terraform_lock_table_name" {
  description = "DynamoDB table name for Terraform state locking"
  type        = string
  default     = "atlasidp-terraform-locks"
}

variable "terraform_lock_table_arn" {
  description = "Optional explicit ARN for the Terraform state lock DynamoDB table"
  type        = string
  default     = ""
}

variable "eks_oidc_provider_arn" {
  description = "EKS OIDC provider ARN for IRSA"
  type        = string
  default     = ""
}

variable "eks_oidc_provider_url" {
  description = "EKS OIDC provider issuer URL for IRSA"
  type        = string
  default     = ""
}

variable "enable_pod_identity" {
  description = "Include pods.eks.amazonaws.com trust policy on the MLOps service role"
  type        = bool
  default     = true
}

variable "create_pod_identity_association" {
  description = "Create an aws_eks_pod_identity_association resource (requires EKS Pod Identity Agent addon)"
  type        = bool
  default     = false
}

variable "mlops_namespace" {
  description = "Kubernetes namespace for the MLOps service account"
  type        = string
  default     = "mlops-serving"
}

variable "mlops_service_account" {
  description = "Kubernetes ServiceAccount name for the MLOps service"
  type        = string
  default     = "mlops-service"
}

variable "model_artifacts_bucket_arn" {
  description = "ARN of the S3 bucket containing MLOps model artifacts"
  type        = string
}

variable "model_artifacts_prefix" {
  description = "Object key prefix within the model artifacts bucket (* for entire bucket)"
  type        = string
  default     = "*"
}

variable "model_artifacts_kms_key_arn" {
  description = "ARN of the KMS key encrypting the model artifacts S3 bucket"
  type        = string
  default     = ""
}

variable "tags" {
  description = "Common FinOps tags applied to all resources"
  type        = map(string)
  default     = {}
}
