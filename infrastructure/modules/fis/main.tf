data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

data "aws_iam_policy_document" "kms" {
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
      values   = ["arn:aws:logs:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:log-group:/aws/fis/*"]
    }
  }
}

resource "aws_kms_key" "fis" {
  description             = "${var.name_prefix} AWS FIS CloudWatch Logs encryption key"
  deletion_window_in_days = 14
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.kms.json

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-fis-kms"
  })
}

resource "aws_cloudwatch_log_group" "fis" {
  name              = "/aws/fis/${var.name_prefix}-chaos-drills"
  retention_in_days = 365
  kms_key_id        = aws_kms_key.fis.arn

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-fis-logs"
  })
}

resource "aws_cloudwatch_metric_alarm" "slo_stop_condition" {
  alarm_name          = "${var.name_prefix}-fis-slo-stop-condition"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "5XXError"
  namespace           = "AtlasIDP/${var.environment}"
  period              = 60
  statistic           = "Sum"
  threshold           = 25
  treat_missing_data  = "notBreaching"
  alarm_description   = "Aborts active AWS FIS chaos experiments if synthetic or service 5xx errors breach the Game Day safety budget."
  alarm_actions       = var.stop_alarm_sns_arns

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-fis-stop-alarm"
  })
}

data "aws_iam_policy_document" "fis_assume" {
  statement {
    sid     = "AllowFISServiceAssumeRole"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["fis.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "fis" {
  name               = "${var.name_prefix}-fis-role"
  assume_role_policy = data.aws_iam_policy_document.fis_assume.json

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-fis-role"
  })
}

data "aws_iam_policy_document" "fis_permissions" {
  statement {
    sid    = "AllowFISLogsDelivery"
    effect = "Allow"
    actions = [
      "logs:CreateLogDelivery",
      "logs:PutResourcePolicy",
      "logs:DescribeResourcePolicies",
      "logs:DescribeLogGroups"
    ]
    resources = [
      aws_cloudwatch_log_group.fis.arn,
      "arn:aws:logs:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:*"
    ]
  }

  statement {
    sid    = "AllowEC2NodeGroupAndNetworkRead"
    effect = "Allow"
    actions = [
      "ec2:DescribeInstances",
      "ec2:DescribeNetworkAcls",
      "ec2:DescribeSubnets",
      "ec2:DescribeVpcs",
      "autoscaling:DescribeAutoScalingGroups",
      "eks:DescribeCluster",
      "eks:DescribeNodegroup"
    ]
    resources = ["*"]
  }

  dynamic "statement" {
    for_each = var.eks_node_group_arn != "" || var.eks_cluster_name != "" ? [1] : []
    content {
      sid    = "AllowEKSNodeGroupTermination"
      effect = "Allow"
      actions = [
        "ec2:TerminateInstances",
        "ec2:StopInstances"
      ]
      resources = ["arn:aws:ec2:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:instance/*"]

      condition {
        test     = "StringEquals"
        variable = "ec2:ResourceTag/Environment"
        values   = [var.environment]
      }
    }
  }

  statement {
    sid    = "AllowSubnetConnectivityDisruption"
    effect = "Allow"
    actions = [
      "ec2:CreateNetworkAcl",
      "ec2:CreateNetworkAclEntry",
      "ec2:ReplaceNetworkAclAssociation",
      "ec2:DeleteNetworkAcl",
      "ec2:DeleteNetworkAclEntry",
      "ec2:CreateTags"
    ]
    resources = [
      "arn:aws:ec2:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:network-acl/*",
      "arn:aws:ec2:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:vpc/*",
      "arn:aws:ec2:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:subnet/*"
    ]
  }

  dynamic "statement" {
    for_each = var.aurora_cluster_arn != "" ? [1] : []
    content {
      sid    = "AllowAuroraClusterFailover"
      effect = "Allow"
      actions = [
        "rds:DescribeDBClusters",
        "rds:FailoverDBCluster"
      ]
      resources = [var.aurora_cluster_arn]
    }
  }
}

resource "aws_iam_role_policy" "fis" {
  name   = "${var.name_prefix}-fis-policy"
  role   = aws_iam_role.fis.id
  policy = data.aws_iam_policy_document.fis_permissions.json
}

# Scenario 1: EKS Application & Kubernetes Workload Pod Disruption
resource "aws_fis_experiment_template" "eks_workload_disruption" {
  count = var.enable_eks_workload_fis && var.eks_cluster_arn != "" ? 1 : 0

  description = "AtlasIDP (${var.environment}): Delete 50% of serving pods to verify topology spread and self-healing recovery."
  role_arn    = aws_iam_role.fis.arn

  stop_condition {
    source = "aws:cloudwatch:alarm"
    value  = aws_cloudwatch_metric_alarm.slo_stop_condition.arn
  }

  log_configuration {
    log_schema_version = 2
    cloudwatch_logs_configuration {
      log_group_arn = "${aws_cloudwatch_log_group.fis.arn}:*"
    }
  }

  experiment_options {
    account_targeting            = "single-account"
    empty_target_resolution_mode = "fail"
  }

  target {
    name           = "mlops_pods"
    resource_type  = "aws:eks:pod"
    selection_mode = "PERCENT(50)"

    parameters = {
      clusterIdentifier = var.eks_cluster_arn
      namespace         = var.workload_namespace
      selectorType      = "labelSelector"
      selectorValue     = var.pod_label_selector
    }
  }

  action {
    name        = "delete_mlops_pods"
    action_id   = "aws:eks:pod-delete"
    description = "Gracefully delete 50% of workload pods and measure Kubernetes ReplicaSet/Rollout recovery."

    parameter {
      key   = "gracePeriodSeconds"
      value = "5"
    }

    parameter {
      key   = "kubernetesServiceAccount"
      value = var.fis_k8s_service_account
    }

    target {
      key   = "Pods"
      value = "mlops_pods"
    }
  }

  tags = merge(var.tags, {
    Name     = "${var.name_prefix}-fis-eks-pod-delete"
    Scenario = "kubernetes-workload-disruption"
  })

  depends_on = [aws_iam_role_policy.fis]
}

# Scenario 2: EKS Managed Node Group Failure
resource "aws_fis_experiment_template" "eks_node_failure" {
  count = var.enable_eks_node_fis && var.eks_node_group_arn != "" ? 1 : 0

  description = "AtlasIDP (${var.environment}): Terminate 50% of EKS node group instances to verify ASG replacement and pod rescheduling."
  role_arn    = aws_iam_role.fis.arn

  stop_condition {
    source = "aws:cloudwatch:alarm"
    value  = aws_cloudwatch_metric_alarm.slo_stop_condition.arn
  }

  log_configuration {
    log_schema_version = 2
    cloudwatch_logs_configuration {
      log_group_arn = "${aws_cloudwatch_log_group.fis.arn}:*"
    }
  }

  experiment_options {
    account_targeting            = "single-account"
    empty_target_resolution_mode = "fail"
  }

  target {
    name           = "eks_nodegroup"
    resource_type  = "aws:eks:nodegroup"
    resource_arns  = [var.eks_node_group_arn]
    selection_mode = "ALL"
  }

  action {
    name        = "terminate_half_nodes"
    action_id   = "aws:eks:terminate-nodegroup-instances"
    description = "Terminate 50% of node group worker instances in ${var.environment}."

    parameter {
      key   = "instanceTerminationPercentage"
      value = "50"
    }

    target {
      key   = "Nodegroups"
      value = "eks_nodegroup"
    }
  }

  tags = merge(var.tags, {
    Name     = "${var.name_prefix}-fis-eks-node-failure"
    Scenario = "eks-node-failure"
  })

  depends_on = [aws_iam_role_policy.fis]
}

# Scenario 3: Private Subnet Network Connectivity Disruption
resource "aws_fis_experiment_template" "network_disruption" {
  count = var.enable_network_fis && length(var.private_subnet_arns) > 0 ? 1 : 0

  description = "AtlasIDP (${var.environment}): Disrupt private subnet connectivity for 2 minutes using reversible FIS NACLs."
  role_arn    = aws_iam_role.fis.arn

  stop_condition {
    source = "aws:cloudwatch:alarm"
    value  = aws_cloudwatch_metric_alarm.slo_stop_condition.arn
  }

  log_configuration {
    log_schema_version = 2
    cloudwatch_logs_configuration {
      log_group_arn = "${aws_cloudwatch_log_group.fis.arn}:*"
    }
  }

  experiment_options {
    account_targeting            = "single-account"
    empty_target_resolution_mode = "fail"
  }

  target {
    name           = "private_subnets"
    resource_type  = "aws:ec2:subnet"
    resource_arns  = var.private_subnet_arns
    selection_mode = "ALL"
  }

  action {
    name        = "disrupt_private_subnet_traffic"
    action_id   = "aws:network:disrupt-connectivity"
    description = "Block private subnet ingress/egress traffic for PT2M with automatic FIS NACL rollback."

    parameter {
      key   = "duration"
      value = "PT2M"
    }

    parameter {
      key   = "scope"
      value = "all"
    }

    target {
      key   = "Subnets"
      value = "private_subnets"
    }
  }

  tags = merge(var.tags, {
    Name     = "${var.name_prefix}-fis-network-disruption"
    Scenario = "network-connectivity-disruption"
  })

  depends_on = [aws_iam_role_policy.fis]
}

# Scenario 4: Aurora PostgreSQL Writer Cluster Failover
resource "aws_fis_experiment_template" "aurora_failover" {
  count = var.enable_aurora_fis && var.aurora_cluster_arn != "" ? 1 : 0

  description = "AtlasIDP (${var.environment}): Force intra-region Aurora DB cluster failover to validate application reconnect and error budget impact."
  role_arn    = aws_iam_role.fis.arn

  stop_condition {
    source = "aws:cloudwatch:alarm"
    value  = aws_cloudwatch_metric_alarm.slo_stop_condition.arn
  }

  log_configuration {
    log_schema_version = 2
    cloudwatch_logs_configuration {
      log_group_arn = "${aws_cloudwatch_log_group.fis.arn}:*"
    }
  }

  experiment_options {
    account_targeting            = "single-account"
    empty_target_resolution_mode = "fail"
  }

  target {
    name           = "aurora_cluster"
    resource_type  = "aws:rds:cluster"
    resource_arns  = [var.aurora_cluster_arn]
    selection_mode = "ALL"
  }

  action {
    name        = "failover_aurora_cluster"
    action_id   = "aws:rds:failover-db-cluster"
    description = "Trigger controlled Aurora DB cluster writer failover in ${var.environment}."

    target {
      key   = "Clusters"
      value = "aurora_cluster"
    }
  }

  tags = merge(var.tags, {
    Name     = "${var.name_prefix}-fis-aurora-failover"
    Scenario = "database-connectivity-disruption"
  })

  depends_on = [aws_iam_role_policy.fis]
}

# Scenario 5: Controlled Regional Ingress Blackhole (triggers Route 53 failover)
resource "aws_fis_experiment_template" "regional_blackhole" {
  count = var.enable_regional_blackhole_fis && length(var.public_subnet_arns) > 0 ? 1 : 0

  description = "AtlasIDP (${var.environment}): Blackhole primary public ingress subnets for 3 minutes to test Route 53 health check failover to Sydney."
  role_arn    = aws_iam_role.fis.arn

  stop_condition {
    source = "aws:cloudwatch:alarm"
    value  = aws_cloudwatch_metric_alarm.slo_stop_condition.arn
  }

  log_configuration {
    log_schema_version = 2
    cloudwatch_logs_configuration {
      log_group_arn = "${aws_cloudwatch_log_group.fis.arn}:*"
    }
  }

  experiment_options {
    account_targeting            = "single-account"
    empty_target_resolution_mode = "fail"
  }

  target {
    name           = "public_subnets"
    resource_type  = "aws:ec2:subnet"
    resource_arns  = var.public_subnet_arns
    selection_mode = "ALL"
  }

  action {
    name        = "blackhole_regional_ingress"
    action_id   = "aws:network:disrupt-connectivity"
    description = "Simulate primary-region ALB unavailability for PT3M to observe Route 53 failover and Sydney readiness."

    parameter {
      key   = "duration"
      value = "PT3M"
    }

    parameter {
      key   = "scope"
      value = "all"
    }

    target {
      key   = "Subnets"
      value = "public_subnets"
    }
  }

  tags = merge(var.tags, {
    Name     = "${var.name_prefix}-fis-regional-blackhole"
    Scenario = "regional-service-disruption"
  })

  depends_on = [aws_iam_role_policy.fis]
}
