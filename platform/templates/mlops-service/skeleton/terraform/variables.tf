variable "service_name" {
  description = "Service name"
  type        = string
  default     = "${{ values.service_name }}"
}

variable "team_name" {
  description = "Owning team name"
  type        = string
  default     = "${{ values.team_name }}"
}

variable "environment" {
  description = "Target environment (dev, staging, production)"
  type        = string
  default     = "${{ values.environment }}"
}

variable "aws_region" {
  description = "Approved AWS region (ap-south-1 or ap-southeast-2)"
  type        = string
  default     = "${{ values.aws_region }}"

  validation {
    condition     = contains(["ap-south-1", "ap-southeast-2"], var.aws_region)
    error_message = "aws_region must be ap-south-1 or ap-southeast-2."
  }
}

variable "owner_email" {
  description = "Service owner contact tag"
  type        = string
  default     = "${{ values.owner_email }}"
}

variable "cost_center" {
  description = "FinOps cost allocation center tag"
  type        = string
  default     = "${{ values.cost_center }}"
}
{% if values.enable_s3_bucket %}

variable "s3_noncurrent_expiration_days" {
  description = "Retention days for noncurrent S3 model artifact versions"
  type        = number
  default     = ${{ values.s3_noncurrent_expiration_days }}
}
{% endif %}
{% if values.enable_iam_role %}

variable "eks_oidc_provider_arn" {
  description = "Optional EKS OIDC provider ARN for IRSA (when blank, EKS Pod Identity trust policy is used)"
  type        = string
  default     = ""
}

variable "eks_oidc_provider_url" {
  description = "Optional EKS OIDC issuer URL (with or without https://) for IRSA sub scoping"
  type        = string
  default     = ""
}
{% if not values.enable_s3_bucket %}

variable "external_s3_bucket_arn" {
  description = "Existing S3 model artifacts bucket ARN when S3 creation is disabled"
  type        = string
  default     = ""
}
{% endif %}
{% endif %}
