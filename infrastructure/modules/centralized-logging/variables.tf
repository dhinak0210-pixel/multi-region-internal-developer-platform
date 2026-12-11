variable "name_prefix" {
  description = "Prefix applied to centralized logging KMS and S3 resources"
  type        = string
  default     = "atlasidp"
}

variable "bucket_name" {
  description = "Globally unique name for the centralized security & audit log S3 bucket"
  type        = string
}

variable "organization_id" {
  description = "Optional AWS Organization ID (o-xxxxxxxxxx) used to restrict log delivery to Org accounts"
  type        = string
  default     = ""
}

variable "retention_days" {
  description = "Number of days to retain centralized audit logs before expiration"
  type        = number
  default     = 365

  validation {
    condition     = var.retention_days >= 90
    error_message = "Audit log retention_days must be at least 90 days for compliance."
  }
}

variable "transition_glacier_days" {
  description = "Number of days after which logs transition to GLACIER storage class"
  type        = number
  default     = 90
}

variable "kms_deletion_window_days" {
  description = "Waiting period before KMS key deletion"
  type        = number
  default     = 30

  validation {
    condition     = var.kms_deletion_window_days >= 7 && var.kms_deletion_window_days <= 30
    error_message = "kms_deletion_window_days must be between 7 and 30."
  }
}

variable "force_destroy" {
  description = "Allow Terraform destroy to purge log objects (keep false in Security/Production accounts)"
  type        = bool
  default     = false
}

variable "tags" {
  description = "Mandatory FinOps resource tags"
  type        = map(string)
  default     = {}
}
