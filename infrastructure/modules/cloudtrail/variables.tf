variable "trail_name" {
  description = "Name of the AWS CloudTrail trail"
  type        = string
  default     = "atlasidp-organization-trail"
}

variable "s3_bucket_name" {
  description = "Destination centralized logging S3 bucket name"
  type        = string
}

variable "s3_key_prefix" {
  description = "Optional S3 key prefix inside the audit bucket"
  type        = string
  default     = ""
}

variable "kms_key_arn" {
  description = "KMS CMK ARN used to encrypt CloudTrail log files and CloudWatch log stream"
  type        = string
}

variable "is_organization_trail" {
  description = "Enable organization-wide CloudTrail across all member accounts (requires management or delegated admin account)"
  type        = bool
  default     = false
}

variable "enable_s3_data_events" {
  description = "Record S3 object-level data events across buckets"
  type        = bool
  default     = true
}

variable "cloudwatch_retention_days" {
  description = "Retention period in days for the CloudTrail CloudWatch Logs group"
  type        = number
  default     = 365

  validation {
    condition     = var.cloudwatch_retention_days >= 365
    error_message = "CloudTrail CloudWatch Logs retention must be at least 365 days."
  }
}

variable "tags" {
  description = "Mandatory FinOps resource tags"
  type        = map(string)
  default     = {}
}
