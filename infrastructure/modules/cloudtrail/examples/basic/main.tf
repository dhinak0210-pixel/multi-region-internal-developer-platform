provider "aws" {
  region = "ap-south-1"
}

module "centralized_logging" {
  source = "../../../centralized-logging"

  name_prefix = "atlasidp-trail-example"
  bucket_name = "atlasidp-trail-example-central-logs"
}

module "cloudtrail" {
  source = "../.."

  trail_name            = "atlasidp-example-trail"
  s3_bucket_name        = module.centralized_logging.bucket_id
  kms_key_arn           = module.centralized_logging.kms_key_arn
  is_organization_trail = false
}
