provider "aws" {
  region = "ap-south-1"
}

module "security_hub" {
  source = "../.."

  enable_fsbp_standard      = true
  enable_cis_standard       = true
  enable_finding_aggregator = true
  linked_regions            = ["ap-southeast-2"]
}
