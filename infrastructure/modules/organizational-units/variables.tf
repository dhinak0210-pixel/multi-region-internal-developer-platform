variable "root_id" {
  description = "AWS Organizations Root ID (r-...) under which top-level OUs are created"
  type        = string
}

variable "organizational_units" {
  description = "Map of logical OU keys to display names"
  type        = map(string)
  default = {
    security        = "Security"
    infrastructure  = "Infrastructure"
    shared_services = "Shared Services"
    development     = "Development"
    staging         = "Staging"
    production      = "Production"
  }
}

variable "accounts" {
  description = "Optional map of AWS member accounts to create and place into OUs"
  type = map(object({
    name                       = string
    email                      = string
    ou_key                     = string
    role_name                  = optional(string, "OrganizationAccountAccessRole")
    iam_user_access_to_billing = optional(string, "DENY")
  }))
  default = {}

  validation {
    condition = alltrue([
      for k, v in var.accounts : contains(keys(var.organizational_units), v.ou_key)
    ])
    error_message = "Every account's ou_key must reference a key defined in organizational_units."
  }
}

variable "tags" {
  description = "Common FinOps tags applied to Organizational Units and accounts"
  type        = map(string)
  default     = {}
}
