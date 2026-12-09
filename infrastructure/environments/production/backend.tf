terraform {
  backend "s3" {
    bucket         = "atlasidp-terraform-state-ap-south-1"
    key            = "production/terraform.tfstate"
    region         = "ap-south-1"
    dynamodb_table = "atlasidp-terraform-locks"
    encrypt        = true
  }
}
