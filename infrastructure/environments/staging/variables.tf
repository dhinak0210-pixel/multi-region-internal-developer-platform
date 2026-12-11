variable "primary_region" {
  description = "Primary AWS region (Mumbai)"
  type        = string
  default     = "ap-south-1"
}

variable "dr_region" {
  description = "Secondary DR AWS region (Sydney)"
  type        = string
  default     = "ap-southeast-2"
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

variable "cost_center" {
  description = "FinOps CostCenter tag value"
  type        = string
  default     = "CC-STAGING-DR"
}

variable "eks_endpoint_public_access" {
  description = "Enable public access to EKS API server endpoints"
  type        = bool
  default     = false
}

variable "eks_node_instance_types" {
  description = "Smallest practical EC2 instance types for staging EKS worker nodes"
  type        = list(string)
  default     = ["t3.medium"]
}

variable "primary_eks_desired_size" {
  description = "Desired EKS worker node count in ap-south-1 staging (2 allows 50% node FIS termination drill)"
  type        = number
  default     = 2
}

variable "dr_eks_desired_size" {
  description = "Desired warm-standby EKS worker node count in ap-southeast-2 staging"
  type        = number
  default     = 1
}

variable "eks_min_size" {
  description = "Minimum EKS worker node count"
  type        = number
  default     = 1
}

variable "eks_max_size" {
  description = "Maximum EKS worker node count"
  type        = number
  default     = 3
}

variable "enable_global_cluster" {
  description = "Deploy Aurora PostgreSQL Global Database spanning ap-south-1 primary and ap-southeast-2 secondary"
  type        = bool
  default     = true
}

variable "global_cluster_identifier" {
  description = "Identifier for staging Aurora Global Database cluster"
  type        = string
  default     = "atlasidp-staging-global-db"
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

variable "primary_db_instance_count" {
  description = "Aurora PostgreSQL instance count in Mumbai staging (bounded to 1 for drill cost control)"
  type        = number
  default     = 1
}

variable "dr_db_instance_count" {
  description = "Aurora PostgreSQL instance count in Sydney staging (bounded to 1 for drill readiness)"
  type        = number
  default     = 1
}

variable "db_instance_class" {
  description = "Smallest Aurora Global Database supported Graviton class"
  type        = string
  default     = "db.r6g.large"
}

variable "db_deletion_protection" {
  description = "Disable deletion protection in ephemeral staging DR environment so teardown.sh can clean up safely"
  type        = bool
  default     = false
}

variable "db_skip_final_snapshot" {
  description = "Skip final snapshot on ephemeral staging DR teardown"
  type        = bool
  default     = true
}

variable "create_github_oidc_provider" {
  description = "Create account-wide GitHub OIDC provider if not already present"
  type        = bool
  default     = false
}

variable "github_repositories" {
  description = "GitHub repositories permitted to assume the staging CI/CD role"
  type        = list(string)
  default     = ["dhinak0210-pixel/multi-region-internal-developer-platform"]
}

variable "terraform_state_bucket_name" {
  description = "Remote Terraform state S3 bucket name"
  type        = string
  default     = "atlasidp-terraform-state-ap-southeast-2"
}

variable "terraform_lock_table_name" {
  description = "Remote Terraform lock DynamoDB table name"
  type        = string
  default     = "atlasidp-terraform-locks"
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days (>= 365 satisfies Checkov CKV_AWS_338)"
  type        = number
  default     = 365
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
  default     = 150
}

variable "enable_route53_failover" {
  description = "Provision Route 53 primary/secondary health checks and failover records (requires route53_zone_id)"
  type        = bool
  default     = false
}

variable "route53_zone_id" {
  description = "Route 53 Hosted Zone ID for staging failover record"
  type        = string
  default     = ""
}

variable "failover_record_name" {
  description = "DNS failover record FQDN"
  type        = string
  default     = "staging.idp.atlasidp.internal"
}

variable "primary_endpoint_fqdn" {
  description = "Primary regional ingress endpoint monitored by Route 53"
  type        = string
  default     = "mumbai-staging.idp.atlasidp.internal"
}

variable "secondary_endpoint_fqdn" {
  description = "Secondary DR regional ingress endpoint monitored by Route 53"
  type        = string
  default     = "sydney-staging.idp.atlasidp.internal"
}

variable "enable_fis_templates" {
  description = "Provision AWS FIS chaos experiment templates in staging"
  type        = bool
  default     = true
}
