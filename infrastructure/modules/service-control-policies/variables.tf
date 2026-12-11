variable "name_prefix" {
  description = "Prefix applied to created AWS Organizations Service Control Policies"
  type        = string
  default     = "atlasidp"
}

variable "allowed_regions" {
  description = "AWS regions permitted for regional API actions (ap-south-1, ap-southeast-2, plus us-east-1 global control plane)"
  type        = list(string)
  default     = ["ap-south-1", "ap-southeast-2", "us-east-1"]
}

variable "exempt_principal_arns" {
  description = "Admin / Break-Glass IAM role ARN patterns exempt from restrictive guardrails (management account is exempt by AWS design)"
  type        = list(string)
  default = [
    "arn:aws:iam::*:role/OrganizationAccountAccessRole",
    "arn:aws:iam::*:role/AtlasIDP-BreakGlassAdmin",
    "arn:aws:iam::*:role/AtlasIDP-SecurityAdmin"
  ]
}

variable "s3_public_access_block_admin_arns" {
  description = "Principals allowed to configure (enable) S3 Public Access Block settings"
  type        = list(string)
  default = [
    "arn:aws:iam::*:role/OrganizationAccountAccessRole",
    "arn:aws:iam::*:role/AtlasIDP-BreakGlassAdmin",
    "arn:aws:iam::*:role/*terraform*",
    "arn:aws:iam::*:role/*github-cicd-role"
  ]
}

variable "policy_attachments" {
  description = "Map of attachment keys to { policy_key, target_id } where policy_key is one of deny_unauthorized_regions, deny_public_s3_and_unencrypted, protect_security_services, prevent_root_and_org_escape"
  type = map(object({
    policy_key = string
    target_id  = string
  }))
  default = {}
}

variable "tags" {
  description = "Common FinOps tags applied to SCP resources"
  type        = map(string)
  default     = {}
}
