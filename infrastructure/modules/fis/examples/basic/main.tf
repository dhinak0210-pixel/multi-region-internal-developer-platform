provider "aws" {
  region = "ap-south-1"
}

module "fis" {
  source = "../.."

  name_prefix                   = "atlasidp-staging"
  environment                   = "staging"
  enable_eks_workload_fis       = false
  enable_eks_node_fis           = false
  enable_network_fis            = false
  enable_aurora_fis             = false
  enable_regional_blackhole_fis = false
}
