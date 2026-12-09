terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.0"
    }
  }
}

provider "aws" {
  region = var.primary_region

  default_tags {
    tags = local.primary_tags
  }
}

provider "aws" {
  alias  = "dr"
  region = var.dr_region

  default_tags {
    tags = local.dr_tags
  }
}

data "aws_caller_identity" "current" {}

locals {
  primary_name         = "atlasidp-prod-mumbai"
  primary_cluster_name = "atlasidp-prod-mumbai-eks"
  primary_vpc_cidr     = "10.50.0.0/16"

  dr_name         = "atlasidp-prod-sydney"
  dr_cluster_name = "atlasidp-prod-sydney-eks"
  dr_vpc_cidr     = "10.60.0.0/16"

  base_tags = {
    Project     = "MultiRegionIDP"
    Environment = "production"
    Team        = var.team
    Service     = var.service
    Owner       = var.owner
    ManagedBy   = "Terraform"
  }

  primary_tags = merge(local.base_tags, {
    Region = var.primary_region
    Role   = "primary"
  })

  dr_tags = merge(local.base_tags, {
    Region = var.dr_region
    Role   = "dr"
  })
}

# ------------------------------------------------------------------------------
# Networking (Primary: ap-south-1, DR: ap-southeast-2)
# ------------------------------------------------------------------------------

module "vpc_primary" {
  source = "../../modules/vpc"

  name                    = local.primary_name
  cluster_name            = local.primary_cluster_name
  cidr_block              = local.primary_vpc_cidr
  public_subnet_cidrs     = ["10.50.1.0/24", "10.50.2.0/24"]
  private_subnet_cidrs    = ["10.50.11.0/24", "10.50.12.0/24"]
  flow_log_retention_days = var.log_retention_days
  tags                    = local.primary_tags
}

module "vpc_dr" {
  source = "../../modules/vpc"
  providers = {
    aws = aws.dr
  }

  name                    = local.dr_name
  cluster_name            = local.dr_cluster_name
  cidr_block              = local.dr_vpc_cidr
  public_subnet_cidrs     = ["10.60.1.0/24", "10.60.2.0/24"]
  private_subnet_cidrs    = ["10.60.11.0/24", "10.60.12.0/24"]
  flow_log_retention_days = var.log_retention_days
  tags                    = local.dr_tags
}

# ------------------------------------------------------------------------------
# Compute (Amazon EKS — Active Primary + Warm Standby DR)
# ------------------------------------------------------------------------------

module "eks_primary" {
  source = "../../modules/eks"

  cluster_name           = local.primary_cluster_name
  private_subnet_ids     = module.vpc_primary.private_subnet_ids
  endpoint_public_access = var.eks_endpoint_public_access
  node_instance_types    = var.primary_eks_node_instance_types
  desired_size           = var.primary_eks_desired_size
  min_size               = var.primary_eks_min_size
  max_size               = var.primary_eks_max_size
  log_retention_days     = var.log_retention_days
  tags                   = local.primary_tags
}

module "eks_dr" {
  source = "../../modules/eks"
  providers = {
    aws = aws.dr
  }

  cluster_name           = local.dr_cluster_name
  private_subnet_ids     = module.vpc_dr.private_subnet_ids
  endpoint_public_access = var.eks_endpoint_public_access
  node_instance_types    = var.dr_eks_node_instance_types
  desired_size           = var.dr_eks_desired_size
  min_size               = var.dr_eks_min_size
  max_size               = var.dr_eks_max_size
  log_retention_days     = var.log_retention_days
  tags                   = local.dr_tags
}

# ------------------------------------------------------------------------------
# Container Registry (ECR with Cross-Region Replication)
# ------------------------------------------------------------------------------

module "ecr_primary" {
  source = "../../modules/ecr"

  repository_name = "atlasidp/prod/platform"
  replication_regions = var.enable_ecr_replication ? [
    {
      region      = var.dr_region
      registry_id = data.aws_caller_identity.current.account_id
    }
  ] : []
  tags = local.primary_tags
}

module "ecr_dr" {
  source = "../../modules/ecr"
  providers = {
    aws = aws.dr
  }

  repository_name = "atlasidp/prod/platform"
  tags            = local.dr_tags
}

# ------------------------------------------------------------------------------
# Object Storage (S3 Model Artifacts with Cross-Region Replication)
# ------------------------------------------------------------------------------

module "s3_artifacts_dr" {
  source = "../../modules/s3-replication"
  providers = {
    aws = aws.dr
  }

  bucket_name        = "atlasidp-prod-model-artifacts-sydney-${data.aws_caller_identity.current.account_id}"
  enable_replication = false
  tags               = local.dr_tags
}

module "s3_artifacts_primary" {
  source = "../../modules/s3-replication"

  bucket_name             = "atlasidp-prod-model-artifacts-mumbai-${data.aws_caller_identity.current.account_id}"
  enable_replication      = true
  destination_bucket_arn  = module.s3_artifacts_dr.bucket_arn
  destination_kms_key_arn = module.s3_artifacts_dr.kms_key_arn
  tags                    = local.primary_tags
}

# ------------------------------------------------------------------------------
# Database (Aurora PostgreSQL Global Database — Primary + DR Secondary)
# ------------------------------------------------------------------------------

module "database_primary" {
  source = "../../modules/database"

  is_primary                = true
  enable_global_cluster     = true
  global_cluster_identifier = var.global_cluster_identifier
  cluster_identifier        = "${local.primary_name}-aurora"
  vpc_id                    = module.vpc_primary.vpc_id
  private_subnet_ids        = module.vpc_primary.private_subnet_ids
  allowed_cidr_blocks       = [local.primary_vpc_cidr]
  database_name             = var.database_name
  master_username           = var.db_master_username
  instance_count            = var.primary_db_instance_count
  instance_class            = var.db_instance_class
  deletion_protection       = var.db_deletion_protection
  skip_final_snapshot       = var.db_skip_final_snapshot
  log_retention_days        = var.log_retention_days
  tags                      = local.primary_tags
}

module "database_dr" {
  source = "../../modules/database"
  providers = {
    aws = aws.dr
  }

  is_primary                = false
  enable_global_cluster     = true
  global_cluster_identifier = module.database_primary.global_cluster_id
  cluster_identifier        = "${local.dr_name}-aurora"
  vpc_id                    = module.vpc_dr.vpc_id
  private_subnet_ids        = module.vpc_dr.private_subnet_ids
  allowed_cidr_blocks       = [local.dr_vpc_cidr]
  instance_count            = var.dr_db_instance_count
  instance_class            = var.db_instance_class
  deletion_protection       = var.db_deletion_protection
  skip_final_snapshot       = true
  log_retention_days        = var.log_retention_days
  tags                      = local.dr_tags

  depends_on = [module.database_primary]
}

# ------------------------------------------------------------------------------
# Identity & Access Management (GitHub OIDC + MLOps Service IRSA / Pod Identity)
# ------------------------------------------------------------------------------

module "iam_primary" {
  source = "../../modules/iam"

  name_prefix                 = local.primary_name
  create_github_oidc_provider = var.create_github_oidc_provider
  create_github_cicd_role     = true
  github_repositories         = var.github_repositories
  ecr_repository_arns         = [module.ecr_primary.repository_arn, module.ecr_dr.repository_arn]
  ecr_kms_key_arns            = [module.ecr_primary.kms_key_arn, module.ecr_dr.kms_key_arn]
  eks_cluster_name            = module.eks_primary.cluster_name
  eks_cluster_arns = [
    "arn:aws:eks:${var.primary_region}:${data.aws_caller_identity.current.account_id}:cluster/${module.eks_primary.cluster_name}",
    "arn:aws:eks:${var.dr_region}:${data.aws_caller_identity.current.account_id}:cluster/${module.eks_dr.cluster_name}"
  ]
  eks_oidc_provider_arn       = module.eks_primary.oidc_provider_arn
  eks_oidc_provider_url       = module.eks_primary.oidc_provider_url
  model_artifacts_bucket_arn  = module.s3_artifacts_primary.bucket_arn
  model_artifacts_kms_key_arn = module.s3_artifacts_primary.kms_key_arn
  terraform_state_bucket_name = var.terraform_state_bucket_name
  terraform_lock_table_name   = var.terraform_lock_table_name
  tags                        = local.primary_tags
}

module "iam_dr" {
  source = "../../modules/iam"
  providers = {
    aws = aws.dr
  }

  name_prefix                 = local.dr_name
  create_github_oidc_provider = false
  create_github_cicd_role     = false
  eks_cluster_name            = module.eks_dr.cluster_name
  eks_oidc_provider_arn       = module.eks_dr.oidc_provider_arn
  eks_oidc_provider_url       = module.eks_dr.oidc_provider_url
  model_artifacts_bucket_arn  = module.s3_artifacts_dr.bucket_arn
  model_artifacts_kms_key_arn = module.s3_artifacts_dr.kms_key_arn
  tags                        = local.dr_tags
}

# ------------------------------------------------------------------------------
# Observability, FinOps Budgets & Route 53 Multi-Region Failover
# ------------------------------------------------------------------------------

module "monitoring_primary" {
  source = "../../modules/monitoring"

  name_prefix               = local.primary_name
  log_group_names           = ["/aws/atlasidp/prod/mumbai/mlops-service", "/aws/atlasidp/prod/mumbai/platform"]
  log_retention_days        = var.log_retention_days
  alert_email_addresses     = var.alert_email_addresses
  aurora_cluster_identifier = module.database_primary.cluster_identifier
  enable_budget_alert       = var.enable_budget_alert
  monthly_budget_limit_usd  = var.monthly_budget_limit_usd
  enable_route53_failover   = var.enable_route53_failover
  route53_zone_id           = var.route53_zone_id
  failover_record_name      = var.failover_record_name
  primary_endpoint_fqdn     = var.primary_endpoint_fqdn
  secondary_endpoint_fqdn   = var.secondary_endpoint_fqdn
  tags                      = local.primary_tags
}

module "monitoring_dr" {
  source = "../../modules/monitoring"
  providers = {
    aws = aws.dr
  }

  name_prefix               = local.dr_name
  log_group_names           = ["/aws/atlasidp/prod/sydney/mlops-service", "/aws/atlasidp/prod/sydney/platform"]
  log_retention_days        = var.log_retention_days
  alert_email_addresses     = var.alert_email_addresses
  aurora_cluster_identifier = module.database_dr.cluster_identifier
  enable_budget_alert       = false
  enable_route53_failover   = false
  tags                      = local.dr_tags
}
