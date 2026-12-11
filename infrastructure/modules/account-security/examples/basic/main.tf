provider "aws" {
  region = "ap-southeast-2"
}

module "account_security" {
  source = "../.."

  name_prefix = "atlasidp-example"
  tags = {
    Project     = "MultiRegionIDP"
    Environment = "dev"
  }
}
