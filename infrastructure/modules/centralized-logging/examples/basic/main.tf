provider "aws" {
  region = "ap-south-1"
}

module "centralized_logging" {
  source = "../.."

  name_prefix = "atlasidp-example"
  bucket_name = "atlasidp-example-central-logs-ap-south-1"
  tags = {
    Project     = "MultiRegionIDP"
    Environment = "security"
  }
}
