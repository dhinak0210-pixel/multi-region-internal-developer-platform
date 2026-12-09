variable "bucket_name" {
  description = "Name of the S3 bucket for model artifacts"
  type        = string
}

variable "enable_replication" {
  description = "Enable Cross-Region Replication (CRR)"
  type        = bool
  default     = false
}

variable "destination_bucket_arn" {
  description = "ARN of the destination S3 bucket for CRR"
  type        = string
  default     = ""
}

variable "destination_kms_key_arn" {
  description = "ARN of the destination KMS key for CRR"
  type        = string
  default     = ""
}

variable "tags" {
  description = "Common tags for all resources"
  type        = map(string)
  default     = {}
}
