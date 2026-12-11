# Configure remote state before running `terraform init` against a live AWS account:
#   terraform init \
#     -backend-config="bucket=<STATE_BUCKET>" \
#     -backend-config="key=services/${{ values.service_name }}/${{ values.environment }}/terraform.tfstate" \
#     -backend-config="region=${{ values.aws_region }}" \
#     -backend-config="dynamodb_table=<LOCK_TABLE>"
terraform {
  backend "s3" {
    encrypt = true
  }
}
