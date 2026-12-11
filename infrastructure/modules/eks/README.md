# Amazon EKS Module

Deploys a hardened Amazon EKS cluster in private subnets with control-plane logging, KMS secrets encryption, managed node groups, OIDC provider for IRSA, and EKS Pod Identity addon support.

## Key Inputs & Outputs

- Inputs: `cluster_name`, `kubernetes_version`, `private_subnet_ids`, `endpoint_public_access`, `enabled_cluster_log_types`, `node_instance_types`, `desired_size`, `min_size`, `max_size`, `tags`
- Outputs: `cluster_name`, `cluster_endpoint`, `cluster_certificate_authority_data`, `oidc_provider_arn`, `oidc_provider_url`
