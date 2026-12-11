variable "create_organization" {
  description = "Whether to create a new AWS Organization (set false if account already belongs to an Organization)"
  type        = bool
  default     = false
}

variable "feature_set" {
  description = "AWS Organizations feature set (ALL required for Service Control Policies)"
  type        = string
  default     = "ALL"

  validation {
    condition     = contains(["ALL", "CONSOLIDATED_BILLING"], var.feature_set)
    error_message = "feature_set must be ALL or CONSOLIDATED_BILLING."
  }
}

variable "aws_service_access_principals" {
  description = "Trusted AWS service principals enabled across the Organization"
  type        = list(string)
  default = [
    "cloudtrail.amazonaws.com",
    "config.amazonaws.com",
    "guardduty.amazonaws.com",
    "securityhub.amazonaws.com",
    "access-analyzer.amazonaws.com"
  ]
}

variable "enabled_policy_types" {
  description = "Policy types enabled on the Organization root"
  type        = list(string)
  default     = ["SERVICE_CONTROL_POLICY", "TAG_POLICY"]
}
