provider "aws" {
  region = "ap-southeast-2"
}

module "guardduty" {
  source = "../.."

  name_prefix = "atlasidp-example"
  tags = {
    Project     = "MultiRegionIDP"
    Environment = "security"
  }
}
