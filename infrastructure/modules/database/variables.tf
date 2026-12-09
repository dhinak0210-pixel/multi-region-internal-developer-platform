variable "is_primary" {
  description = "Whether this cluster is the primary Aurora Global Database cluster (creates aws_rds_global_cluster) or a secondary DR replica"
  type        = bool
  default     = true
}

variable "enable_global_cluster" {
  description = "Whether to attach the cluster to an Aurora Global Database (set false for standalone regional dev/staging clusters)"
  type        = bool
  default     = true
}

variable "global_cluster_identifier" {
  description = "Identifier for the Aurora Global Database cluster"
  type        = string
  default     = "atlasidp-global-db"
}

variable "cluster_identifier" {
  description = "Regional Aurora PostgreSQL cluster identifier"
  type        = string
}

variable "vpc_id" {
  description = "VPC ID where the Aurora security group is created"
  type        = string
}

variable "private_subnet_ids" {
  description = "List of private subnet IDs for the Aurora DB subnet group"
  type        = list(string)
}

variable "allowed_cidr_blocks" {
  description = "List of CIDR blocks allowed to connect to PostgreSQL (port 5432)"
  type        = list(string)
  default     = []
}

variable "allowed_security_group_ids" {
  description = "List of security group IDs allowed to connect to PostgreSQL (port 5432)"
  type        = list(string)
  default     = []
}

variable "engine_version" {
  description = "Aurora PostgreSQL engine version"
  type        = string
  default     = "16.4"
}

variable "parameter_group_family" {
  description = "Aurora PostgreSQL parameter group family matching engine_version"
  type        = string
  default     = "aurora-postgresql16"
}

variable "database_name" {
  description = "Initial database name created on the primary cluster"
  type        = string
  default     = "atlasidp"
}

variable "master_username" {
  description = "Master username for the primary Aurora cluster"
  type        = string
  default     = "atlasidp_admin"
}

variable "master_password" {
  description = "Optional explicit master password; leave null to use AWS Secrets Manager managed master password"
  type        = string
  default     = null
  sensitive   = true
}

variable "instance_count" {
  description = "Number of Aurora cluster instances in this region"
  type        = number
  default     = 2
}

variable "instance_class" {
  description = "RDS instance class for Aurora PostgreSQL instances"
  type        = string
  default     = "db.r6g.large"
}

variable "backup_retention_period" {
  description = "Number of days to retain automated snapshots"
  type        = number
  default     = 7
}

variable "preferred_backup_window" {
  description = "Daily UTC time range for automated backups"
  type        = string
  default     = "02:00-03:00"
}

variable "preferred_maintenance_window" {
  description = "Weekly UTC maintenance window"
  type        = string
  default     = "sun:04:00-sun:05:00"
}

variable "skip_final_snapshot" {
  description = "Whether to skip final snapshot on cluster deletion"
  type        = bool
  default     = false
}

variable "deletion_protection" {
  description = "Whether deletion protection is enabled on the cluster and global cluster"
  type        = bool
  default     = true
}

variable "enable_global_write_forwarding" {
  description = "Enable Aurora Global Database write forwarding on secondary read-only clusters"
  type        = bool
  default     = false
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days for PostgreSQL logs"
  type        = number
  default     = 30
}

variable "kms_deletion_window_in_days" {
  description = "KMS key deletion window in days"
  type        = number
  default     = 7
}

variable "tags" {
  description = "Common FinOps tags applied to all resources"
  type        = map(string)
  default     = {}
}
