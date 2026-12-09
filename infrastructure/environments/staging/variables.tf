variable "aws_region" {
  description = "AWS region for the staging environment"
  type        = string
  default     = "ap-south-1"
}

variable "team" {
  description = "FinOps Team tag value"
  type        = string
  default     = "platform-engineering"
}

variable "service" {
  description = "FinOps Service tag value"
  type        = string
  default     = "idp-core"
}

variable "owner" {
  description = "FinOps Owner tag value"
  type        = string
  default     = "platform-sre@atlasidp.internal"
}

variable "eks_endpoint_public_access" {
  description = "Enable public access to the EKS API server endpoint"
  type        = bool
  default     = false
}

variable "eks_node_instance_types" {
  description = "EC2 instance types for staging EKS worker nodes"
  type        = list(string)
  default     = ["t3.large"]
}

variable "eks_desired_size" {
  description = "Desired EKS worker node count"
  type        = number
  default     = 2
}

variable "eks_min_size" {
  description = "Minimum EKS worker node count"
  type        = number
  default     = 1
}

variable "eks_max_size" {
  description = "Maximum EKS worker node count"
  type        = number
  default     = 4
}

variable "enable_global_cluster" {
  description = "Attach staging Aurora cluster to a Global Database wrapper"
  type        = bool
  default     = false
}

variable "database_name" {
  description = "Initial PostgreSQL database name"
  type        = string
  default     = "atlasidp_staging"
}

variable "db_master_username" {
  description = "Master username for staging Aurora PostgreSQL"
  type        = string
  default     = "atlasidp_admin"
}

variable "db_instance_count" {
  description = "Number of Aurora PostgreSQL instances in staging"
  type        = number
  default     = 1
}

variable "db_instance_class" {
  description = "Instance class for staging Aurora PostgreSQL"
  type        = string
  default     = "db.r6g.large"
}

variable "db_deletion_protection" {
  description = "Enable deletion protection on staging Aurora cluster"
  type        = bool
  default     = false
}

variable "db_skip_final_snapshot" {
  description = "Skip final snapshot when destroying staging Aurora cluster"
  type        = bool
  default     = false
}

variable "create_github_oidc_provider" {
  description = "Create the account-wide GitHub Actions OIDC provider (false if already provisioned)"
  type        = bool
  default     = false
}

variable "github_repositories" {
  description = "GitHub repositories permitted to assume the staging CI/CD role"
  type        = list(string)
  default     = ["atlasidp/atlasidp", "atlasidp/platform-gitops"]
}

variable "terraform_state_bucket_name" {
  description = "Remote Terraform state S3 bucket name"
  type        = string
  default     = "atlasidp-terraform-state-ap-south-1"
}

variable "terraform_lock_table_name" {
  description = "Remote Terraform lock DynamoDB table name"
  type        = string
  default     = "atlasidp-terraform-locks"
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days"
  type        = number
  default     = 14
}

variable "alert_email_addresses" {
  description = "Email addresses subscribed to staging monitoring and budget alerts"
  type        = list(string)
  default     = []
}

variable "enable_budget_alert" {
  description = "Enable AWS Budgets monthly cost alert for staging"
  type        = bool
  default     = true
}

variable "monthly_budget_limit_usd" {
  description = "Monthly AWS budget threshold in USD for staging"
  type        = number
  default     = 750
}
