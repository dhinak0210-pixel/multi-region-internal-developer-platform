output "global_cluster_id" {
  description = "Identifier of the Aurora Global Database cluster"
  value       = var.is_primary ? try(aws_rds_global_cluster.this[0].id, null) : var.global_cluster_identifier
}

output "global_cluster_arn" {
  description = "ARN of the Aurora Global Database cluster (populated when is_primary and enable_global_cluster are true)"
  value       = try(aws_rds_global_cluster.this[0].arn, null)
}

output "cluster_id" {
  description = "Aurora regional cluster ID"
  value       = aws_rds_cluster.this.id
}

output "cluster_arn" {
  description = "Aurora regional cluster ARN"
  value       = aws_rds_cluster.this.arn
}

output "cluster_identifier" {
  description = "Aurora regional cluster identifier"
  value       = aws_rds_cluster.this.cluster_identifier
}

output "cluster_endpoint" {
  description = "Writer endpoint of the Aurora cluster"
  value       = aws_rds_cluster.this.endpoint
}

output "cluster_reader_endpoint" {
  description = "Reader endpoint of the Aurora cluster"
  value       = aws_rds_cluster.this.reader_endpoint
}

output "cluster_port" {
  description = "Database port of the Aurora cluster"
  value       = aws_rds_cluster.this.port
}

output "database_name" {
  description = "Initial database name"
  value       = aws_rds_cluster.this.database_name
}

output "master_user_secret_arn" {
  description = "ARN of the Secrets Manager secret holding the managed master password (if enabled)"
  value       = try(aws_rds_cluster.this.master_user_secret[0].secret_arn, null)
}

output "db_subnet_group_name" {
  description = "Name of the Aurora DB subnet group"
  value       = aws_db_subnet_group.this.name
}

output "security_group_id" {
  description = "ID of the Aurora security group"
  value       = aws_security_group.rds.id
}

output "kms_key_arn" {
  description = "ARN of the KMS key encrypting the regional Aurora cluster"
  value       = aws_kms_key.rds.arn
}

output "instance_ids" {
  description = "List of Aurora cluster instance IDs"
  value       = aws_rds_cluster_instance.this[*].id
}

output "instance_endpoints" {
  description = "List of Aurora cluster instance endpoints"
  value       = aws_rds_cluster_instance.this[*].endpoint
}
