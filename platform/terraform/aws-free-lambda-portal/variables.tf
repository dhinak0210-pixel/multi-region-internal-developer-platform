variable "aws_region" {
  description = "AWS region for the Always Free Lambda public URL (ap-southeast-2 permitted under org SCP)"
  type        = string
  default     = "ap-southeast-2"
}

variable "function_name" {
  description = "Name of the AtlasIDP Lambda portal & MLOps inference function"
  type        = string
  default     = "atlasidp-portal-api"
}

variable "package_path" {
  description = "Path to the built Lambda deployment zip bundle"
  type        = string
  default     = "./dist/atlasidp-lambda.zip"
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention window in days"
  type        = number
  default     = 7
}

variable "environment" {
  description = "FinOps Environment tag value"
  type        = string
  default     = "dev"
}

variable "team" {
  description = "FinOps Team tag value"
  type        = string
  default     = "platform-engineering"
}

variable "service" {
  description = "FinOps Service tag value"
  type        = string
  default     = "atlasidp-lambda-portal"
}

variable "owner" {
  description = "FinOps Owner tag value"
  type        = string
  default     = "platform-sre@atlasidp.internal"
}
