variable "aws_region" {
  description = "Primary AWS region hosting Terraform remote state and lock table"
  type        = string
  default     = "ap-south-1"
}

variable "state_bucket_name" {
  description = "Globally unique S3 bucket name for Terraform remote state"
  type        = string
  default     = "atlasidp-terraform-state-ap-south-1"
}

variable "lock_table_name" {
  description = "DynamoDB table name for Terraform state locking"
  type        = string
  default     = "atlasidp-terraform-locks"
}

variable "enable_deletion_protection" {
  description = "Enable DynamoDB deletion protection on the Terraform lock table"
  type        = bool
  default     = true
}

variable "environment" {
  description = "Environment tag for bootstrap resources"
  type        = string
  default     = "shared"
}

variable "team" {
  description = "FinOps Team tag value"
  type        = string
  default     = "platform-engineering"
}

variable "service" {
  description = "FinOps Service tag value"
  type        = string
  default     = "terraform-state-backend"
}

variable "owner" {
  description = "FinOps Owner tag value"
  type        = string
  default     = "platform-sre@atlasidp.internal"
}
