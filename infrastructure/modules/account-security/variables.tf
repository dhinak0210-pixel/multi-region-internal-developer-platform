variable "name_prefix" {
  description = "Prefix for account security baselines and Access Analyzer"
  type        = string
  default     = "atlasidp"
}

variable "enable_s3_account_public_access_block" {
  description = "Enable all four account-level S3 Block Public Access controls"
  type        = bool
  default     = true
}

variable "manage_ebs_default_encryption" {
  description = "Enforce default EBS encryption and assign a customer-managed KMS key"
  type        = bool
  default     = true
}

variable "manage_password_policy" {
  description = "Apply CIS-aligned IAM password policy"
  type        = bool
  default     = true
}

variable "enable_access_analyzer" {
  description = "Enable IAM Access Analyzer in the target region"
  type        = bool
  default     = true
}

variable "analyzer_type" {
  description = "IAM Access Analyzer scope: ACCOUNT or ORGANIZATION"
  type        = string
  default     = "ACCOUNT"

  validation {
    condition     = contains(["ACCOUNT", "ORGANIZATION"], var.analyzer_type)
    error_message = "analyzer_type must be ACCOUNT or ORGANIZATION."
  }
}

variable "tags" {
  description = "Mandatory FinOps resource tags"
  type        = map(string)
  default     = {}
}
