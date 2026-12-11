variable "name_prefix" {
  description = "Prefix applied to AWS FIS roles, stop-condition alarms, log groups, and experiment templates"
  type        = string
  default     = "atlasidp-staging"
}

variable "environment" {
  description = "Environment label — restricted to non-production (dev or staging) for safety"
  type        = string
  default     = "staging"

  validation {
    condition     = contains(["dev", "staging"], var.environment)
    error_message = "FIS chaos experiment templates must target dev or staging environments only, never production directly."
  }
}

variable "eks_cluster_name" {
  description = "Target EKS cluster name used for IAM resource scoping"
  type        = string
  default     = ""
}

variable "eks_cluster_arn" {
  description = "ARN of the EKS cluster (from module.eks.cluster_arn)"
  type        = string
  default     = ""
}

variable "eks_node_group_arn" {
  description = "ARN of the EKS managed node group (from module.eks.node_group_arn)"
  type        = string
  default     = ""
}

variable "workload_namespace" {
  description = "Kubernetes namespace targeted by pod disruption experiments"
  type        = string
  default     = "mlops-production"
}

variable "pod_label_selector" {
  description = "Kubernetes pod label selector targeted by aws:eks:pod-delete"
  type        = string
  default     = "app=mlops-inference-api"
}

variable "fis_k8s_service_account" {
  description = "Kubernetes ServiceAccount bound to FIS RBAC permissions inside the target namespace"
  type        = string
  default     = "fis-eks-sa"
}

variable "private_subnet_arns" {
  description = "Private subnet ARNs targeted by subnet connectivity disruption experiments"
  type        = list(string)
  default     = []
}

variable "public_subnet_arns" {
  description = "Public/ingress subnet ARNs targeted by controlled regional ingress blackhole tests"
  type        = list(string)
  default     = []
}

variable "aurora_cluster_arn" {
  description = "ARN of the Aurora PostgreSQL DB cluster targeted by aws:rds:failover-db-cluster"
  type        = string
  default     = ""
}

variable "enable_eks_workload_fis" {
  description = "Create AWS FIS template for EKS pod deletion (requires eks_cluster_arn)"
  type        = bool
  default     = true
}

variable "enable_eks_node_fis" {
  description = "Create AWS FIS template for 50% nodegroup termination (requires eks_node_group_arn)"
  type        = bool
  default     = true
}

variable "enable_network_fis" {
  description = "Create AWS FIS template for private subnet connectivity disruption"
  type        = bool
  default     = true
}

variable "enable_aurora_fis" {
  description = "Create AWS FIS template for Aurora writer cluster failover"
  type        = bool
  default     = true
}

variable "enable_regional_blackhole_fis" {
  description = "Create AWS FIS template simulating regional ALB ingress loss via public subnet NACL blackhole"
  type        = bool
  default     = true
}

variable "stop_alarm_sns_arns" {
  description = "Optional SNS topic ARNs notified when the FIS SLO stop-condition alarm triggers"
  type        = list(string)
  default     = []
}

variable "tags" {
  description = "Mandatory FinOps resource tags"
  type        = map(string)
  default     = {}
}
