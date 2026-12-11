variable "primary_region" {
  description = "Primary AWS region"
  type        = string
  default     = "ap-south-1"
}

variable "dr_region" {
  description = "Secondary disaster recovery AWS region"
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

variable "eks_endpoint_public_access" {
  description = "Enable public access to EKS API server endpoints"
  type        = bool
  default     = false
}

variable "primary_eks_node_instance_types" {
  description = "EC2 instance types for primary EKS worker nodes"
  type        = list(string)
  default     = ["m6i.large"]
}

variable "primary_eks_desired_size" {
  description = "Desired worker node count in primary region"
  type        = number
  default     = 3
}

variable "primary_eks_min_size" {
  description = "Minimum worker node count in primary region"
  type        = number
  default     = 2
}

variable "primary_eks_max_size" {
  description = "Maximum worker node count in primary region"
  type        = number
  default     = 8
}

variable "dr_eks_node_instance_types" {
  description = "EC2 instance types for DR warm-standby EKS worker nodes"
  type        = list(string)
  default     = ["t3.medium"]
}

variable "dr_eks_desired_size" {
  description = "Desired worker node count in DR warm-standby region"
  type        = number
  default     = 1
}

variable "dr_eks_min_size" {
  description = "Minimum worker node count in DR warm-standby region"
  type        = number
  default     = 1
}

variable "dr_eks_max_size" {
  description = "Maximum worker node count in DR warm-standby region"
  type        = number
  default     = 4
}

variable "enable_ecr_replication" {
  description = "Configure account-region ECR cross-region replication from primary to DR"
  type        = bool
  default     = true
}

variable "global_cluster_identifier" {
  description = "Aurora PostgreSQL Global Database cluster identifier"
  type        = string
  default     = "atlasidp-prod-global-db"
}

variable "database_name" {
  description = "Initial PostgreSQL database name"
  type        = string
  default     = "atlasidp"
}

variable "db_master_username" {
  description = "Master username for production Aurora PostgreSQL"
  type        = string
  default     = "atlasidp_admin"
}

variable "primary_db_instance_count" {
  description = "Number of Aurora instances in primary region (writer + reader)"
  type        = number
  default     = 2
}

variable "dr_db_instance_count" {
  description = "Number of Aurora instances in DR region"
  type        = number
  default     = 1
}

variable "db_instance_class" {
  description = "Instance class for production Aurora PostgreSQL"
  type        = string
  default     = "db.r6g.large"
}

variable "db_deletion_protection" {
  description = "Enable deletion protection on production Aurora clusters"
  type        = bool
  default     = true
}

variable "db_skip_final_snapshot" {
  description = "Skip final snapshot when destroying primary Aurora cluster"
  type        = bool
  default     = false
}

variable "create_github_oidc_provider" {
  description = "Create the account-wide GitHub Actions OIDC provider"
  type        = bool
  default     = true
}

variable "github_repositories" {
  description = "GitHub repositories permitted to assume the production CI/CD role"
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
  default     = 90
}

variable "alert_email_addresses" {
  description = "Email addresses subscribed to production monitoring and budget alerts"
  type        = list(string)
  default     = []
}

variable "enable_budget_alert" {
  description = "Enable AWS Budgets monthly cost alert for production"
  type        = bool
  default     = true
}

variable "monthly_budget_limit_usd" {
  description = "Monthly AWS budget threshold in USD for production"
  type        = number
  default     = 2200
}

variable "enable_route53_failover" {
  description = "Enable Route 53 health checks and primary/secondary DNS failover"
  type        = bool
  default     = false
}

variable "route53_zone_id" {
  description = "Route 53 hosted zone ID for failover DNS records"
  type        = string
  default     = ""
}

variable "failover_record_name" {
  description = "DNS record name for active-passive failover"
  type        = string
  default     = "idp.atlasidp.internal"
}

variable "primary_endpoint_fqdn" {
  description = "Primary regional ingress endpoint FQDN"
  type        = string
  default     = ""
}

variable "secondary_endpoint_fqdn" {
  description = "Secondary DR regional ingress endpoint FQDN"
  type        = string
  default     = ""
}
