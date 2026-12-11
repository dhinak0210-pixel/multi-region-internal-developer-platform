# Observability & Route 53 Failover Module

Configures KMS-encrypted CloudWatch log groups, SNS alerting, Aurora/CloudWatch alarms, AWS Budgets alerts, and optional Route 53 health checks + primary/secondary failover records.

## Key Inputs & Outputs

- Inputs: `name_prefix`, `log_group_names`, `alert_email_addresses`, `enable_budget_alert`, `monthly_budget_limit_usd`, `enable_route53_failover`, `route53_zone_id`, `primary_endpoint_fqdn`, `secondary_endpoint_fqdn`, `tags`
- Outputs: `kms_key_arn`, `log_group_arns`, `sns_topic_arn`, `budget_id`, `primary_health_check_id`, `secondary_health_check_id`
