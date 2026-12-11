variable "name_prefix" {
  description = "Prefix for monitoring, alerting, and DNS failover resources"
  type        = string
}

variable "log_group_names" {
  description = "List of CloudWatch log group names to create with KMS encryption and retention"
  type        = list(string)
  default     = []
}

variable "log_retention_days" {
  description = "Retention period in days for CloudWatch log groups"
  type        = number
  default     = 30
}

variable "alert_email_addresses" {
  description = "Optional email addresses subscribed to the SNS alert topic and AWS Budget alerts"
  type        = list(string)
  default     = []
}

variable "aurora_cluster_identifier" {
  description = "Optional Aurora cluster identifier to monitor with CloudWatch CPU and connection alarms"
  type        = string
  default     = ""
}

variable "aurora_max_connections_threshold" {
  description = "Threshold for Aurora DatabaseConnections CloudWatch alarm"
  type        = number
  default     = 100
}

variable "enable_budget_alert" {
  description = "Whether to provision an AWS Budgets monthly cost alert"
  type        = bool
  default     = true
}

variable "monthly_budget_limit_usd" {
  description = "Monthly AWS cost budget limit in USD"
  type        = number
  default     = 1500
}

variable "budget_project_tag" {
  description = "Optional Project cost allocation tag value filter for AWS Budgets (leave empty for account-wide budget)"
  type        = string
  default     = ""
}

variable "enable_route53_failover" {
  description = "Toggle Route 53 health checks and primary/secondary DNS failover records"
  type        = bool
  default     = false
}

variable "route53_zone_id" {
  description = "Route 53 hosted zone ID for failover DNS records"
  type        = string
  default     = ""
}

variable "failover_record_name" {
  description = "DNS record name for multi-region failover (e.g., idp.atlasidp.internal)"
  type        = string
  default     = "idp.atlasidp.internal"
}

variable "failover_record_ttl" {
  description = "DNS TTL in seconds for CNAME failover records"
  type        = number
  default     = 60
}

variable "primary_endpoint_fqdn" {
  description = "Primary regional endpoint FQDN used for Route 53 health check and CNAME failover record"
  type        = string
  default     = ""
}

variable "secondary_endpoint_fqdn" {
  description = "Secondary DR regional endpoint FQDN used for Route 53 health check and CNAME failover record"
  type        = string
  default     = ""
}

variable "primary_alb_dns_name" {
  description = "Optional primary ALB DNS name (switches primary failover record to Route 53 Alias)"
  type        = string
  default     = ""
}

variable "primary_alb_zone_id" {
  description = "Hosted zone ID of the primary ALB when primary_alb_dns_name is set"
  type        = string
  default     = ""
}

variable "secondary_alb_dns_name" {
  description = "Optional secondary ALB DNS name (switches secondary failover record to Route 53 Alias)"
  type        = string
  default     = ""
}

variable "secondary_alb_zone_id" {
  description = "Hosted zone ID of the secondary ALB when secondary_alb_dns_name is set"
  type        = string
  default     = ""
}

variable "health_check_port" {
  description = "Port probed by Route 53 health checks"
  type        = number
  default     = 443
}

variable "health_check_type" {
  description = "Route 53 health check protocol type (HTTPS, HTTP, TCP)"
  type        = string
  default     = "HTTPS"
}

variable "health_check_path" {
  description = "HTTP/HTTPS endpoint path probed by Route 53 health checks"
  type        = string
  default     = "/health"
}

variable "health_check_failure_threshold" {
  description = "Number of consecutive failed health checks before triggering failover"
  type        = number
  default     = 3
}

variable "health_check_request_interval" {
  description = "Route 53 health check interval in seconds (10 or 30)"
  type        = number
  default     = 30
}

variable "tags" {
  description = "Common FinOps tags applied to all resources"
  type        = map(string)
  default     = {}
}
