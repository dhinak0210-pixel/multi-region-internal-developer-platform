data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

locals {
  primary_health_check_fqdn   = var.primary_endpoint_fqdn != "" ? var.primary_endpoint_fqdn : var.primary_alb_dns_name
  secondary_health_check_fqdn = var.secondary_endpoint_fqdn != "" ? var.secondary_endpoint_fqdn : var.secondary_alb_dns_name
}

data "aws_iam_policy_document" "monitoring_kms" {
  statement {
    sid    = "EnableRootAccountPermissions"
    effect = "Allow"

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }

    actions   = ["kms:*"]
    resources = ["*"]
  }

  statement {
    sid    = "AllowCloudWatchLogsUse"
    effect = "Allow"

    principals {
      type        = "Service"
      identifiers = ["logs.${data.aws_region.current.name}.amazonaws.com"]
    }

    actions = [
      "kms:Encrypt*",
      "kms:Decrypt*",
      "kms:ReEncrypt*",
      "kms:GenerateDataKey*",
      "kms:Describe*"
    ]
    resources = ["*"]

    condition {
      test     = "ArnLike"
      variable = "kms:EncryptionContext:aws:logs:arn"
      values   = ["arn:aws:logs:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:log-group:*"]
    }
  }

  statement {
    sid    = "AllowMonitoringServicesPublishToEncryptedSNS"
    effect = "Allow"

    principals {
      type = "Service"
      identifiers = [
        "cloudwatch.amazonaws.com",
        "budgets.amazonaws.com",
        "events.amazonaws.com",
        "sns.amazonaws.com"
      ]
    }

    actions = [
      "kms:Decrypt",
      "kms:GenerateDataKey*"
    ]
    resources = ["*"]
  }
}

resource "aws_kms_key" "monitoring" {
  description             = "KMS CMK for CloudWatch log groups and SNS alert topic (${var.name_prefix})"
  deletion_window_in_days = 7
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.monitoring_kms.json

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-monitoring-kms"
  })
}

resource "aws_kms_alias" "monitoring" {
  name          = "alias/${var.name_prefix}-monitoring"
  target_key_id = aws_kms_key.monitoring.key_id
}

# ------------------------------------------------------------------------------
# CloudWatch Log Groups
# ------------------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "this" {
  for_each = toset(var.log_group_names)

  name              = each.value
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.monitoring.arn

  tags = var.tags
}

# ------------------------------------------------------------------------------
# SNS Alert Topic & Subscriptions
# ------------------------------------------------------------------------------

resource "aws_sns_topic" "alerts" {
  name              = "${var.name_prefix}-alerts"
  kms_master_key_id = aws_kms_key.monitoring.arn

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-alerts"
  })
}

data "aws_iam_policy_document" "sns_alerts" {
  statement {
    sid     = "AllowMonitoringAndBudgetsPublish"
    effect  = "Allow"
    actions = ["SNS:Publish"]

    principals {
      type = "Service"
      identifiers = [
        "cloudwatch.amazonaws.com",
        "budgets.amazonaws.com",
        "events.amazonaws.com"
      ]
    }

    resources = [aws_sns_topic.alerts.arn]
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.sns_alerts.json
}

resource "aws_sns_topic_subscription" "email" {
  for_each = toset(var.alert_email_addresses)

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = each.value
}

# ------------------------------------------------------------------------------
# CloudWatch Alarms (Aurora PostgreSQL)
# ------------------------------------------------------------------------------

resource "aws_cloudwatch_metric_alarm" "aurora_cpu" {
  count = var.aurora_cluster_identifier != "" ? 1 : 0

  alarm_name          = "${var.name_prefix}-aurora-high-cpu"
  alarm_description   = "Triggers when Aurora PostgreSQL cluster CPU utilization exceeds 80%"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "CPUUtilization"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  threshold           = 80
  treat_missing_data  = "notBreaching"

  dimensions = {
    DBClusterIdentifier = var.aurora_cluster_identifier
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
  ok_actions    = [aws_sns_topic.alerts.arn]

  tags = var.tags
}

resource "aws_cloudwatch_metric_alarm" "aurora_connections" {
  count = var.aurora_cluster_identifier != "" ? 1 : 0

  alarm_name          = "${var.name_prefix}-aurora-high-connections"
  alarm_description   = "Triggers when Aurora PostgreSQL database connections exceed threshold"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "DatabaseConnections"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  threshold           = var.aurora_max_connections_threshold
  treat_missing_data  = "notBreaching"

  dimensions = {
    DBClusterIdentifier = var.aurora_cluster_identifier
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
  ok_actions    = [aws_sns_topic.alerts.arn]

  tags = var.tags
}

# ------------------------------------------------------------------------------
# AWS Budgets Monthly Cost Alert
# ------------------------------------------------------------------------------

resource "aws_budgets_budget" "monthly" {
  count = var.enable_budget_alert ? 1 : 0

  name         = "${var.name_prefix}-monthly-budget"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "cost_filter" {
    for_each = var.budget_project_tag != "" ? [1] : []
    content {
      name   = "TagKeyValue"
      values = [format("Project$%s", var.budget_project_tag)]
    }
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_sns_topic_arns  = [aws_sns_topic.alerts.arn]
    subscriber_email_addresses = var.alert_email_addresses
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_sns_topic_arns  = [aws_sns_topic.alerts.arn]
    subscriber_email_addresses = var.alert_email_addresses
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_sns_topic_arns  = [aws_sns_topic.alerts.arn]
    subscriber_email_addresses = var.alert_email_addresses
  }

  tags = var.tags

  depends_on = [aws_sns_topic_policy.alerts]
}

# ------------------------------------------------------------------------------
# Route 53 Health Checks & Active-Passive Failover Records (Optional)
# ------------------------------------------------------------------------------

resource "aws_route53_health_check" "primary" {
  count = var.enable_route53_failover ? 1 : 0

  fqdn              = local.primary_health_check_fqdn
  port              = var.health_check_port
  type              = var.health_check_type
  resource_path     = var.health_check_path
  failure_threshold = var.health_check_failure_threshold
  request_interval  = var.health_check_request_interval
  measure_latency   = true

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-primary-hc"
  })

  lifecycle {
    precondition {
      condition     = local.primary_health_check_fqdn != ""
      error_message = "primary_endpoint_fqdn or primary_alb_dns_name must be set when enable_route53_failover is true."
    }
  }
}

resource "aws_route53_health_check" "secondary" {
  count = var.enable_route53_failover && local.secondary_health_check_fqdn != "" ? 1 : 0

  fqdn              = local.secondary_health_check_fqdn
  port              = var.health_check_port
  type              = var.health_check_type
  resource_path     = var.health_check_path
  failure_threshold = var.health_check_failure_threshold
  request_interval  = var.health_check_request_interval
  measure_latency   = true

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-secondary-hc"
  })
}

resource "aws_route53_record" "primary" {
  count = var.enable_route53_failover ? 1 : 0

  zone_id         = var.route53_zone_id
  name            = var.failover_record_name
  type            = var.primary_alb_dns_name != "" ? "A" : "CNAME"
  ttl             = var.primary_alb_dns_name != "" ? null : var.failover_record_ttl
  records         = var.primary_alb_dns_name != "" ? null : [var.primary_endpoint_fqdn]
  set_identifier  = "${var.name_prefix}-primary"
  health_check_id = aws_route53_health_check.primary[0].id

  failover_routing_policy {
    type = "PRIMARY"
  }

  dynamic "alias" {
    for_each = var.primary_alb_dns_name != "" ? [1] : []
    content {
      name                   = var.primary_alb_dns_name
      zone_id                = var.primary_alb_zone_id
      evaluate_target_health = true
    }
  }

  lifecycle {
    precondition {
      condition     = var.route53_zone_id != "" && var.failover_record_name != ""
      error_message = "route53_zone_id and failover_record_name must be set when enable_route53_failover is true."
    }
  }
}

resource "aws_route53_record" "secondary" {
  count = var.enable_route53_failover && (var.secondary_endpoint_fqdn != "" || var.secondary_alb_dns_name != "") ? 1 : 0

  zone_id         = var.route53_zone_id
  name            = var.failover_record_name
  type            = var.secondary_alb_dns_name != "" ? "A" : "CNAME"
  ttl             = var.secondary_alb_dns_name != "" ? null : var.failover_record_ttl
  records         = var.secondary_alb_dns_name != "" ? null : [var.secondary_endpoint_fqdn]
  set_identifier  = "${var.name_prefix}-secondary"
  health_check_id = try(aws_route53_health_check.secondary[0].id, null)

  failover_routing_policy {
    type = "SECONDARY"
  }

  dynamic "alias" {
    for_each = var.secondary_alb_dns_name != "" ? [1] : []
    content {
      name                   = var.secondary_alb_dns_name
      zone_id                = var.secondary_alb_zone_id
      evaluate_target_health = true
    }
  }
}
