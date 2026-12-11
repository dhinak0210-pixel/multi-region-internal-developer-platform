variable "name_prefix" {
  description = "Prefix applied to GuardDuty tags"
  type        = string
  default     = "atlasidp"
}

variable "finding_publishing_frequency" {
  description = "Frequency for publishing updated GuardDuty findings"
  type        = string
  default     = "FIFTEEN_MINUTES"

  validation {
    condition     = contains(["FIFTEEN_MINUTES", "ONE_HOUR", "SIX_HOURS"], var.finding_publishing_frequency)
    error_message = "finding_publishing_frequency must be FIFTEEN_MINUTES, ONE_HOUR, or SIX_HOURS."
  }
}

variable "enabled_features" {
  description = "GuardDuty detector protection features to enable"
  type        = list(string)
  default = [
    "S3_DATA_EVENTS",
    "EKS_AUDIT_LOGS",
    "EBS_MALWARE_PROTECTION",
    "RDS_LOGIN_EVENTS",
    "LAMBDA_NETWORK_LOGS"
  ]
}

variable "findings_destination_arn" {
  description = "Optional S3 bucket ARN for exporting encrypted GuardDuty findings (e.g., central Security bucket)"
  type        = string
  default     = ""
}

variable "kms_key_arn" {
  description = "KMS CMK ARN used to encrypt exported GuardDuty findings when findings_destination_arn is set"
  type        = string
  default     = ""
}

variable "delegated_admin_account_id" {
  description = "Optional Security account ID to designate as Organization GuardDuty delegated administrator"
  type        = string
  default     = ""
}

variable "auto_enable_organization_members" {
  description = "Auto-enable GuardDuty for all member accounts when delegated_admin_account_id is configured"
  type        = string
  default     = "ALL"

  validation {
    condition     = contains(["NEW", "ALL", "NONE"], var.auto_enable_organization_members)
    error_message = "auto_enable_organization_members must be NEW, ALL, or NONE."
  }
}

variable "tags" {
  description = "Mandatory FinOps resource tags"
  type        = map(string)
  default     = {}
}
