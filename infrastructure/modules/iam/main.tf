data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

locals {
  github_oidc_provider_arn = var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : (
    var.existing_github_oidc_provider_arn != "" ? var.existing_github_oidc_provider_arn : "arn:aws:iam::${data.aws_caller_identity.current.account_id}:oidc-provider/token.actions.githubusercontent.com"
  )

  github_allowed_subjects = length(var.github_allowed_subjects) > 0 ? var.github_allowed_subjects : flatten([
    for repo in var.github_repositories : [
      for ref in var.github_allowed_refs : "repo:${repo}:${ref}"
    ]
  ])

  ecr_repository_arns = length(var.ecr_repository_arns) > 0 ? var.ecr_repository_arns : [
    "arn:aws:ecr:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:repository/atlasidp/*"
  ]

  eks_cluster_arns = length(var.eks_cluster_arns) > 0 ? var.eks_cluster_arns : (
    var.eks_cluster_name != "" ? [
      "arn:aws:eks:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:cluster/${var.eks_cluster_name}"
      ] : [
      "arn:aws:eks:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:cluster/atlasidp*"
    ]
  )

  terraform_state_bucket_arn = var.terraform_state_bucket_arn != "" ? var.terraform_state_bucket_arn : "arn:aws:s3:::${var.terraform_state_bucket_name}"
  terraform_lock_table_arn   = var.terraform_lock_table_arn != "" ? var.terraform_lock_table_arn : "arn:aws:dynamodb:${var.terraform_state_region}:${data.aws_caller_identity.current.account_id}:table/${var.terraform_lock_table_name}"
}

# ------------------------------------------------------------------------------
# GitHub Actions OIDC Provider & Least-Privilege CI/CD Role
# ------------------------------------------------------------------------------

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 1 : 0

  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = var.github_oidc_thumbprints

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-github-oidc"
  })
}

data "aws_iam_policy_document" "github_cicd_assume" {
  count = var.create_github_cicd_role ? 1 : 0

  statement {
    sid     = "AllowGitHubActionsOIDC"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = local.github_allowed_subjects
    }
  }
}

resource "aws_iam_role" "github_cicd" {
  count = var.create_github_cicd_role ? 1 : 0

  name                 = "${var.name_prefix}-github-cicd-role"
  description          = "Least-privilege IAM role for GitHub Actions CI/CD (ECR push, EKS describe, Terraform S3 state)"
  max_session_duration = 3600
  assume_role_policy   = data.aws_iam_policy_document.github_cicd_assume[0].json

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-github-cicd-role"
  })
}

data "aws_iam_policy_document" "github_cicd" {
  count = var.create_github_cicd_role ? 1 : 0

  statement {
    sid       = "ECRGetAuthorizationToken"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid    = "ECRPushAndRead"
    effect = "Allow"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:CompleteLayerUpload",
      "ecr:DescribeImages",
      "ecr:DescribeRepositories",
      "ecr:GetDownloadUrlForLayer",
      "ecr:InitiateLayerUpload",
      "ecr:ListImages",
      "ecr:PutImage",
      "ecr:UploadLayerPart"
    ]
    resources = local.ecr_repository_arns
  }

  dynamic "statement" {
    for_each = length(var.ecr_kms_key_arns) > 0 ? [1] : []
    content {
      sid    = "ECRKmsEncryptDecrypt"
      effect = "Allow"
      actions = [
        "kms:Decrypt",
        "kms:DescribeKey",
        "kms:GenerateDataKey"
      ]
      resources = var.ecr_kms_key_arns
    }
  }

  statement {
    sid    = "EKSDescribeCluster"
    effect = "Allow"
    actions = [
      "eks:DescribeCluster",
      "eks:DescribeNodegroup",
      "eks:DescribeUpdate",
      "eks:ListNodegroups",
      "eks:ListUpdates"
    ]
    resources = local.eks_cluster_arns
  }

  statement {
    sid       = "TerraformStateListBucket"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [local.terraform_state_bucket_arn]
  }

  statement {
    sid    = "TerraformStateObjectAccess"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject"
    ]
    resources = ["${local.terraform_state_bucket_arn}/*"]
  }

  dynamic "statement" {
    for_each = var.terraform_state_kms_key_arn != "" ? [1] : []
    content {
      sid    = "TerraformStateKmsAccess"
      effect = "Allow"
      actions = [
        "kms:Decrypt",
        "kms:DescribeKey",
        "kms:Encrypt",
        "kms:GenerateDataKey"
      ]
      resources = [var.terraform_state_kms_key_arn]
    }
  }

  statement {
    sid    = "TerraformStateLocking"
    effect = "Allow"
    actions = [
      "dynamodb:DescribeTable",
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:DeleteItem"
    ]
    resources = [local.terraform_lock_table_arn]
  }
}

resource "aws_iam_policy" "github_cicd" {
  count = var.create_github_cicd_role ? 1 : 0

  name        = "${var.name_prefix}-github-cicd-policy"
  description = "Least-privilege CI/CD permissions for ECR push, EKS describe, and Terraform remote state"
  policy      = data.aws_iam_policy_document.github_cicd[0].json

  tags = var.tags
}

resource "aws_iam_role_policy_attachment" "github_cicd" {
  count = var.create_github_cicd_role ? 1 : 0

  role       = aws_iam_role.github_cicd[0].name
  policy_arn = aws_iam_policy.github_cicd[0].arn
}

# ------------------------------------------------------------------------------
# MLOps Service EKS Pod Identity / IRSA Role (Read S3 Model Artifacts)
# ------------------------------------------------------------------------------

data "aws_iam_policy_document" "mlops_service_assume" {
  dynamic "statement" {
    for_each = var.eks_oidc_provider_arn != "" && var.eks_oidc_provider_url != "" ? [1] : []
    content {
      sid     = "AllowEKSIRSA"
      effect  = "Allow"
      actions = ["sts:AssumeRoleWithWebIdentity"]

      principals {
        type        = "Federated"
        identifiers = [var.eks_oidc_provider_arn]
      }

      condition {
        test     = "StringEquals"
        variable = "${replace(var.eks_oidc_provider_url, "https://", "")}:aud"
        values   = ["sts.amazonaws.com"]
      }

      condition {
        test     = "StringEquals"
        variable = "${replace(var.eks_oidc_provider_url, "https://", "")}:sub"
        values   = ["system:serviceaccount:${var.mlops_namespace}:${var.mlops_service_account}"]
      }
    }
  }

  dynamic "statement" {
    for_each = var.enable_pod_identity ? [1] : []
    content {
      sid     = "AllowEKSPodIdentity"
      effect  = "Allow"
      actions = ["sts:AssumeRole", "sts:TagSession"]

      principals {
        type        = "Service"
        identifiers = ["pods.eks.amazonaws.com"]
      }

      condition {
        test     = "StringEquals"
        variable = "aws:SourceAccount"
        values   = [data.aws_caller_identity.current.account_id]
      }

      dynamic "condition" {
        for_each = var.eks_cluster_name != "" ? [1] : []
        content {
          test     = "ArnEquals"
          variable = "aws:SourceArn"
          values   = ["arn:aws:eks:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:cluster/${var.eks_cluster_name}"]
        }
      }
    }
  }
}

resource "aws_iam_role" "mlops_service" {
  name                 = "${var.name_prefix}-mlops-service-role"
  description          = "EKS Pod Identity and IRSA role granting MLOps service read-only access to S3 model artifacts"
  max_session_duration = 3600
  assume_role_policy   = data.aws_iam_policy_document.mlops_service_assume.json

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-mlops-service-role"
  })
}

data "aws_iam_policy_document" "mlops_s3_read" {
  statement {
    sid       = "ListModelArtifactsBucket"
    effect    = "Allow"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [var.model_artifacts_bucket_arn]
  }

  statement {
    sid    = "ReadModelArtifactsObjects"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:GetObjectVersion",
      "s3:GetObjectTagging"
    ]
    resources = ["${var.model_artifacts_bucket_arn}/${var.model_artifacts_prefix}"]
  }

  dynamic "statement" {
    for_each = var.model_artifacts_kms_key_arn != "" ? [1] : []
    content {
      sid       = "DecryptModelArtifacts"
      effect    = "Allow"
      actions   = ["kms:Decrypt", "kms:DescribeKey"]
      resources = [var.model_artifacts_kms_key_arn]
    }
  }
}

resource "aws_iam_policy" "mlops_s3_read" {
  name        = "${var.name_prefix}-mlops-s3-read-policy"
  description = "Least-privilege read-only policy for MLOps model artifacts bucket"
  policy      = data.aws_iam_policy_document.mlops_s3_read.json

  tags = var.tags
}

resource "aws_iam_role_policy_attachment" "mlops_s3_read" {
  role       = aws_iam_role.mlops_service.name
  policy_arn = aws_iam_policy.mlops_s3_read.arn
}

resource "aws_eks_pod_identity_association" "mlops_service" {
  count = var.create_pod_identity_association ? 1 : 0

  cluster_name    = var.eks_cluster_name
  namespace       = var.mlops_namespace
  service_account = var.mlops_service_account
  role_arn        = aws_iam_role.mlops_service.arn

  tags = var.tags
}
