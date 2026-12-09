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
  region = "ap-south-1"

  default_tags {
    tags = local.tags
  }
}

data "aws_caller_identity" "current" {}

locals {
  name         = "atlasidp-mumbai"
  cluster_name = "atlasidp-mumbai-eks"
  vpc_cidr     = "10.10.0.0/16"

  tags = {
    Project     = "MultiRegionIDP"
    Environment = var.environment
    Team        = var.team
    Service     = var.service
    Region      = "ap-south-1"
    Owner       = var.owner
    ManagedBy   = "Terraform"
  }
}

module "vpc" {
  source = "../../modules/vpc"

  name                    = local.name
  cluster_name            = local.cluster_name
  cidr_block              = local.vpc_cidr
  public_subnet_cidrs     = ["10.10.1.0/24", "10.10.2.0/24"]
  private_subnet_cidrs    = ["10.10.11.0/24", "10.10.12.0/24"]
  flow_log_retention_days = var.log_retention_days
  tags                    = local.tags
}

module "eks" {
  source = "../../modules/eks"

  cluster_name           = local.cluster_name
  private_subnet_ids     = module.vpc.private_subnet_ids
  endpoint_public_access = var.eks_endpoint_public_access
  node_instance_types    = var.eks_node_instance_types
  desired_size           = var.eks_desired_size
  min_size               = var.eks_min_size
  max_size               = var.eks_max_size
  log_retention_days     = var.log_retention_days
  tags                   = local.tags
}

module "ecr" {
  source = "../../modules/ecr"

  repository_name = "atlasidp/platform"
  replication_regions = [
    {
      region      = "ap-southeast-2"
      registry_id = data.aws_caller_identity.current.account_id
    }
  ]
  tags = local.tags
}

module "s3_artifacts" {
  source = "../../modules/s3-replication"

  bucket_name             = "atlasidp-model-artifacts-mumbai-${data.aws_caller_identity.current.account_id}"
  enable_replication      = true
  destination_bucket_arn  = "arn:aws:s3:::atlasidp-model-artifacts-sydney-${data.aws_caller_identity.current.account_id}"
  destination_kms_key_arn = var.dr_s3_kms_key_arn
  tags                    = local.tags
}

module "database" {
  source = "../../modules/database"

  is_primary                = true
  enable_global_cluster     = true
  global_cluster_identifier = var.global_cluster_identifier
  cluster_identifier        = "${local.name}-aurora"
  vpc_id                    = module.vpc.vpc_id
  private_subnet_ids        = module.vpc.private_subnet_ids
  allowed_cidr_blocks       = [local.vpc_cidr]
  database_name             = var.database_name
  master_username           = var.db_master_username
  instance_count            = var.db_instance_count
  instance_class            = var.db_instance_class
  deletion_protection       = var.db_deletion_protection
  skip_final_snapshot       = var.db_skip_final_snapshot
  log_retention_days        = var.log_retention_days
  tags                      = local.tags
}

module "iam" {
  source = "../../modules/iam"

  name_prefix                 = local.name
  create_github_oidc_provider = var.create_github_oidc_provider
  create_github_cicd_role     = true
  github_repositories         = var.github_repositories
  ecr_repository_arns         = [module.ecr.repository_arn]
  ecr_kms_key_arns            = [module.ecr.kms_key_arn]
  eks_cluster_name            = module.eks.cluster_name
  eks_oidc_provider_arn       = module.eks.oidc_provider_arn
  eks_oidc_provider_url       = module.eks.oidc_provider_url
  model_artifacts_bucket_arn  = module.s3_artifacts.bucket_arn
  model_artifacts_kms_key_arn = module.s3_artifacts.kms_key_arn
  terraform_state_bucket_name = var.terraform_state_bucket_name
  terraform_lock_table_name   = var.terraform_lock_table_name
  tags                        = local.tags
}

module "monitoring" {
  source = "../../modules/monitoring"

  name_prefix               = local.name
  log_group_names           = ["/aws/atlasidp/mumbai/mlops-service", "/aws/atlasidp/mumbai/platform"]
  log_retention_days        = var.log_retention_days
  alert_email_addresses     = var.alert_email_addresses
  aurora_cluster_identifier = module.database.cluster_identifier
  enable_budget_alert       = var.enable_budget_alert
  monthly_budget_limit_usd  = var.monthly_budget_limit_usd
  enable_route53_failover   = var.enable_route53_failover
  route53_zone_id           = var.route53_zone_id
  failover_record_name      = var.failover_record_name
  primary_endpoint_fqdn     = var.primary_endpoint_fqdn
  secondary_endpoint_fqdn   = var.secondary_endpoint_fqdn
  tags                      = local.tags
}
