output "detector_id" {
  description = "GuardDuty detector ID in the target region"
  value       = aws_guardduty_detector.this.id
}

output "detector_arn" {
  description = "GuardDuty detector ARN"
  value       = aws_guardduty_detector.this.arn
}

output "account_id" {
  description = "AWS account ID owning the detector"
  value       = aws_guardduty_detector.this.account_id
}
