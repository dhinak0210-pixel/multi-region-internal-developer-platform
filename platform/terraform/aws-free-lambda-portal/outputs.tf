output "function_url" {
  description = "Public Always Free HTTPS URL for the AtlasIDP Portal and MLOps API"
  value       = aws_lambda_function_url.public.function_url
}

output "function_name" {
  description = "Deployed AWS Lambda function name"
  value       = aws_lambda_function.portal_api.function_name
}

output "function_arn" {
  description = "ARN of the deployed AWS Lambda function"
  value       = aws_lambda_function.portal_api.arn
}

output "log_group_name" {
  description = "CloudWatch Log Group storing Lambda execution logs"
  value       = aws_cloudwatch_log_group.lambda.name
}

output "account_id" {
  description = "AWS Account ID hosting the deployment"
  value       = data.aws_caller_identity.current.account_id
}
