# VPC Networking Module

Provisions an isolated regional VPC with multi-AZ public and private subnets, Internet Gateway, NAT Gateway, VPC Flow Logs encrypted to CloudWatch, and Kubernetes ELB discovery tags (`kubernetes.io/cluster/<cluster_name>`).

## Key Inputs & Outputs

- Inputs: `name`, `cluster_name`, `cidr_block`, `public_subnet_cidrs`, `private_subnet_cidrs`, `flow_log_retention_days`, `tags`
- Outputs: `vpc_id`, `public_subnet_ids`, `private_subnet_ids`
