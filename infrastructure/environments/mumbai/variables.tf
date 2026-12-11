variable "environment" {
  description = "FinOps Environment tag value"
  type        = string
  default     = "primary"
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
  description = "EC2 instance types for EKS worker nodes"
  type        = list(string)
  default     = ["t3.medium"]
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

variable "dr_s3_kms_key_arn" {
  description = "KMS key ARN of the Sydney DR S3 bucket for cross-region replication encryption"
  type        = string
  default     = ""
}

variable "global_cluster_identifier" {
  description = "Aurora Global Database cluster identifier shared with Sydney DR"
  type        = string
  default     = "atlasidp-global-db"
}

variable "database_name" {
  description = "Initial PostgreSQL database name"
  type        = string
  default     = "atlasidp"
}

variable "db_master_username" {
  description = "Master username for Aurora PostgreSQL"
  type        = string
  default     = "atlasidp_admin"
}

variable "db_instance_count" {
  description = "Number of Aurora PostgreSQL instances in Mumbai"
  type        = number
  default     = 2
}

variable "db_instance_class" {
  description = "Instance class for Aurora PostgreSQL"
  type        = string
  default     = "db.r6g.large"
}

variable "db_deletion_protection" {
  description = "Enable deletion protection on Aurora global and regional clusters"
  type        = bool
  default     = true
}

variable "db_skip_final_snapshot" {
  description = "Skip final snapshot when destroying Aurora cluster"
  type        = bool
  default     = false
}

variable "create_github_oidc_provider" {
  description = "Create the account-wide GitHub Actions OIDC provider"
  type        = bool
  default     = true
}

variable "github_repositories" {
  description = "GitHub repositories permitted to assume the CI/CD OIDC role"
  type        = list(string)
  default     = ["dhinak0210-pixel/multi-region-internal-developer-platform"]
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
  default     = 30
}

variable "alert_email_addresses" {
  description = "Email addresses subscribed to monitoring and budget alerts"
  type        = list(string)
  default     = []
}

variable "enable_budget_alert" {
  description = "Enable AWS Budgets monthly cost alert"
  type        = bool
  default     = true
}

variable "monthly_budget_limit_usd" {
  description = "Monthly AWS budget threshold in USD"
  type        = number
  default     = 1500
}

variable "enable_route53_failover" {
  description = "Enable Route 53 health checks and primary/secondary failover records"
  type        = bool
  default     = false
}

variable "route53_zone_id" {
  description = "Route 53 hosted zone ID for failover DNS records"
  type        = string
  default     = ""
}

variable "failover_record_name" {
  description = "DNS record name for multi-region failover"
  type        = string
  default     = "idp.atlasidp.internal"
}

variable "primary_endpoint_fqdn" {
  description = "Mumbai primary ingress endpoint FQDN"
  type        = string
  default     = ""
}

variable "secondary_endpoint_fqdn" {
  description = "Sydney DR ingress endpoint FQDN"
  type        = string
  default     = ""
}
