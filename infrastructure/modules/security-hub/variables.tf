variable "enable_fsbp_standard" {
  description = "Enable AWS Foundational Security Best Practices v1.0.0 standard"
  type        = bool
  default     = true
}

variable "enable_cis_standard" {
  description = "Enable CIS AWS Foundations Benchmark v1.4.0 standard"
  type        = bool
  default     = true
}

variable "additional_standard_arns" {
  description = "Additional Security Hub standard ARNs to subscribe to"
  type        = list(string)
  default     = []
}

variable "enable_finding_aggregator" {
  description = "Enable cross-region finding aggregation (deploy once in home aggregation region, e.g. ap-south-1)"
  type        = bool
  default     = false
}

variable "finding_aggregator_linking_mode" {
  description = "Security Hub finding aggregator linking mode"
  type        = string
  default     = "SPECIFIED_REGIONS"

  validation {
    condition     = contains(["ALL_REGIONS", "ALL_REGIONS_EXCEPT_SPECIFIED", "SPECIFIED_REGIONS"], var.finding_aggregator_linking_mode)
    error_message = "finding_aggregator_linking_mode must be ALL_REGIONS, ALL_REGIONS_EXCEPT_SPECIFIED, or SPECIFIED_REGIONS."
  }
}

variable "linked_regions" {
  description = "Secondary approved regions linked into the Security Hub aggregator"
  type        = list(string)
  default     = ["ap-southeast-2"]
}

variable "delegated_admin_account_id" {
  description = "Optional Security account ID to designate as Organization Security Hub delegated admin"
  type        = string
  default     = ""
}

variable "auto_enable_org_members" {
  description = "Automatically enable Security Hub across new Organization accounts"
  type        = bool
  default     = true
}
