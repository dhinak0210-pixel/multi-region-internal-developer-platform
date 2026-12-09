variable "environment" {
  description = "FinOps Environment tag value"
  type        = string
  default     = "dr"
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
  description = "Desired EKS worker node count (warm standby)"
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

variable "global_cluster_identifier" {
  description = "Existing Aurora Global Database cluster identifier created by Mumbai primary"
  type        = string
  default     = "atlasidp-global-db"
}

variable "db_instance_count" {
  description = "Number of Aurora PostgreSQL read-replica instances in Sydney DR"
  type        = number
  default     = 1
}

variable "db_instance_class" {
  description = "Instance class for Aurora PostgreSQL in Sydney DR"
  type        = string
  default     = "db.r6g.large"
}

variable "db_deletion_protection" {
  description = "Enable deletion protection on Aurora DR cluster"
  type        = bool
  default     = true
}

variable "db_skip_final_snapshot" {
  description = "Skip final snapshot when destroying Aurora DR cluster"
  type        = bool
  default     = true
}

variable "create_github_cicd_role" {
  description = "Create a regional GitHub CI/CD role (typically false when Mumbai manages the account CI/CD role)"
  type        = bool
  default     = false
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days"
  type        = number
  default     = 30
}

variable "alert_email_addresses" {
  description = "Email addresses subscribed to Sydney DR SNS alerts"
  type        = list(string)
  default     = []
}

variable "enable_budget_alert" {
  description = "Enable AWS Budgets alert in Sydney stack (typically managed by primary)"
  type        = bool
  default     = false
}

variable "monthly_budget_limit_usd" {
  description = "Monthly AWS budget threshold in USD if enabled"
  type        = number
  default     = 750
}
