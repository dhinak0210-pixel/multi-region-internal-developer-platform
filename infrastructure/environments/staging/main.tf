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
  primary_name     = "atlasidp-staging-mumbai"
  dr_name          = "atlasidp-staging-sydney"
  primary_vpc_cidr = "10.40.0.0/16"
  dr_vpc_cidr      = "10.41.0.0/16"

  common_tags = {
    Project     = "MultiRegionIDP"
    Environment = "staging"
    Team        = var.team
    Service     = var.service
    Owner       = var.owner
    CostCenter  = var.cost_center
    ManagedBy   = "Terraform"
  }

  primary_tags = merge(local.common_tags, {
    Region = var.primary_region
    Role   = "primary"
  })

  dr_tags = merge(local.common_tags, {
    Region = var.dr_region
    Role   = "standby-dr"
  })
}

# ------------------------------------------------------------------------------
# Networking (Mumbai Primary + Sydney Warm Standby)
# ------------------------------------------------------------------------------

module "vpc_primary" {
  source = "../../modules/vpc"

  name                    = local.primary_name
  cluster_name            = "${local.primary_name}-eks"
  cidr_block              = local.primary_vpc_cidr
  public_subnet_cidrs     = ["10.40.1.0/24", "10.40.2.0/24"]
  private_subnet_cidrs    = ["10.40.11.0/24", "10.40.12.0/24"]
  flow_log_retention_days = var.log_retention_days
  tags                    = local.primary_tags
}

module "vpc_dr" {
  source = "../../modules/vpc"
  providers = {
    aws = aws.dr
  }

  name                    = local.dr_name
  cluster_name            = "${local.dr_name}-eks"
  cidr_block              = local.dr_vpc_cidr
  public_subnet_cidrs     = ["10.41.1.0/24", "10.41.2.0/24"]
  private_subnet_cidrs    = ["10.41.11.0/24", "10.41.12.0/24"]
  flow_log_retention_days = var.log_retention_days
  tags                    = local.dr_tags
}

# ------------------------------------------------------------------------------
# Amazon EKS Clusters (Bounded Staging Compute)
# ------------------------------------------------------------------------------

module "eks_primary" {
  source = "../../modules/eks"

  cluster_name           = "${local.primary_name}-eks"
  private_subnet_ids     = module.vpc_primary.private_subnet_ids
  endpoint_public_access = var.eks_endpoint_public_access
  node_instance_types    = var.eks_node_instance_types
  desired_size           = var.primary_eks_desired_size
  min_size               = var.eks_min_size
  max_size               = var.eks_max_size
  log_retention_days     = var.log_retention_days
  tags                   = local.primary_tags
}

module "eks_dr" {
  source = "../../modules/eks"
  providers = {
    aws = aws.dr
  }

  cluster_name           = "${local.dr_name}-eks"
  private_subnet_ids     = module.vpc_dr.private_subnet_ids
  endpoint_public_access = var.eks_endpoint_public_access
  node_instance_types    = var.eks_node_instance_types
  desired_size           = var.dr_eks_desired_size
  min_size               = var.eks_min_size
  max_size               = var.eks_max_size
  log_retention_days     = var.log_retention_days
  tags                   = local.dr_tags
}

# ------------------------------------------------------------------------------
# Amazon ECR with Cross-Region Replication (ap-south-1 -> ap-southeast-2)
# ------------------------------------------------------------------------------

module "ecr_primary" {
  source = "../../modules/ecr"

  repository_name = "atlasidp/staging/platform"
  replication_regions = [
    {
      region      = var.dr_region
      registry_id = data.aws_caller_identity.current.account_id
    }
  ]
  tags = local.primary_tags
}

module "ecr_dr" {
  source = "../../modules/ecr"
  providers = {
    aws = aws.dr
  }

  repository_name = "atlasidp/staging/platform"
  tags            = local.dr_tags
}

# ------------------------------------------------------------------------------
# S3 Model Artifacts with Cross-Region Replication
# ------------------------------------------------------------------------------

module "s3_artifacts_dr" {
  source = "../../modules/s3-replication"
  providers = {
    aws = aws.dr
  }

  bucket_name        = "atlasidp-staging-model-artifacts-sydney-${data.aws_caller_identity.current.account_id}"
  enable_replication = false
  tags               = local.dr_tags
}

module "s3_artifacts_primary" {
  source = "../../modules/s3-replication"

  bucket_name             = "atlasidp-staging-model-artifacts-mumbai-${data.aws_caller_identity.current.account_id}"
  enable_replication      = true
  destination_bucket_arn  = module.s3_artifacts_dr.bucket_arn
  destination_kms_key_arn = module.s3_artifacts_dr.kms_key_arn
  tags                    = local.primary_tags
}

# ------------------------------------------------------------------------------
# Aurora PostgreSQL Global Database (Bounded Staging Drill Topology)
# ------------------------------------------------------------------------------

module "database_primary" {
  source = "../../modules/database"

  is_primary                = true
  enable_global_cluster     = var.enable_global_cluster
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
  enable_global_cluster     = var.enable_global_cluster
  global_cluster_identifier = var.enable_global_cluster ? module.database_primary.global_cluster_id : "${local.dr_name}-standalone"
  cluster_identifier        = "${local.dr_name}-aurora"
  vpc_id                    = module.vpc_dr.vpc_id
  private_subnet_ids        = module.vpc_dr.private_subnet_ids
  allowed_cidr_blocks       = [local.dr_vpc_cidr]
  database_name             = var.enable_global_cluster ? null : var.database_name
  master_username           = var.enable_global_cluster ? null : var.db_master_username
  instance_count            = var.dr_db_instance_count
  instance_class            = var.db_instance_class
  deletion_protection       = var.db_deletion_protection
  skip_final_snapshot       = var.db_skip_final_snapshot
  log_retention_days        = var.log_retention_days
  tags                      = local.dr_tags

  depends_on = [module.database_primary]
}

# ------------------------------------------------------------------------------
# IAM & GitHub OIDC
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
  eks_cluster_arns            = [module.eks_primary.cluster_arn, module.eks_dr.cluster_arn]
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
# Observability, Budgets & Route 53 Failover
# ------------------------------------------------------------------------------

module "monitoring_primary" {
  source = "../../modules/monitoring"

  name_prefix               = local.primary_name
  log_group_names           = ["/aws/atlasidp/staging/mumbai/mlops-service", "/aws/atlasidp/staging/mumbai/platform"]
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
  log_group_names           = ["/aws/atlasidp/staging/sydney/mlops-service", "/aws/atlasidp/staging/sydney/platform"]
  log_retention_days        = var.log_retention_days
  alert_email_addresses     = var.alert_email_addresses
  aurora_cluster_identifier = module.database_dr.cluster_identifier
  enable_budget_alert       = false
  enable_route53_failover   = false
  tags                      = local.dr_tags
}

# ------------------------------------------------------------------------------
# AWS Fault Injection Service (FIS) Staging Chaos Templates
# ------------------------------------------------------------------------------

module "fis" {
  source = "../../modules/fis"

  name_prefix                   = local.primary_name
  environment                   = "staging"
  eks_cluster_name              = module.eks_primary.cluster_name
  eks_cluster_arn               = module.eks_primary.cluster_arn
  eks_node_group_arn            = module.eks_primary.node_group_arn
  private_subnet_arns           = module.vpc_primary.private_subnet_arns
  public_subnet_arns            = module.vpc_primary.public_subnet_arns
  aurora_cluster_arn            = module.database_primary.cluster_arn
  enable_eks_workload_fis       = var.enable_fis_templates
  enable_eks_node_fis           = var.enable_fis_templates
  enable_network_fis            = var.enable_fis_templates
  enable_aurora_fis             = var.enable_fis_templates
  enable_regional_blackhole_fis = var.enable_fis_templates
  stop_alarm_sns_arns           = [module.monitoring_primary.sns_topic_arn]
  tags                          = local.primary_tags
}
