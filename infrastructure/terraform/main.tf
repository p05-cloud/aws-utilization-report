# AWS Utilization Report - Terraform Configuration
# =================================================
# This module deploys the AWS Utilization Report as a Lambda function
# with all required IAM roles, S3 bucket, and EventBridge schedule.

terraform {
  required_version = ">= 1.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 4.0.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = ">= 2.0.0"
    }
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "aws-utilization-report"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

# -----------------------------------------------------
# Data Sources
# -----------------------------------------------------

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

# -----------------------------------------------------
# S3 Bucket for Reports
# -----------------------------------------------------

resource "aws_s3_bucket" "reports" {
  count  = var.create_s3_bucket ? 1 : 0
  bucket = var.s3_bucket_name

  tags = {
    Name = "utilization-reports"
  }
}

resource "aws_s3_bucket_versioning" "reports" {
  count  = var.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.reports[0].id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "reports" {
  count  = var.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.reports[0].id

  rule {
    id     = "expire-old-reports"
    status = "Enabled"

    expiration {
      days = var.report_retention_days
    }

    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "reports" {
  count  = var.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.reports[0].id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# -----------------------------------------------------
# IAM Role for Lambda
# -----------------------------------------------------

resource "aws_iam_role" "lambda" {
  name = "${var.function_name}-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "lambda" {
  name = "${var.function_name}-policy"
  role = aws_iam_role.lambda.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "EC2Permissions"
        Effect = "Allow"
        Action = [
          "ec2:DescribeInstances",
          "ec2:DescribeVolumes"
        ]
        Resource = "*"
      },
      {
        Sid    = "RDSPermissions"
        Effect = "Allow"
        Action = [
          "rds:DescribeDBInstances"
        ]
        Resource = "*"
      },
      {
        Sid    = "ECSPermissions"
        Effect = "Allow"
        Action = [
          "ecs:ListClusters",
          "ecs:ListServices",
          "ecs:DescribeServices"
        ]
        Resource = "*"
      },
      {
        Sid    = "CloudWatchPermissions"
        Effect = "Allow"
        Action = [
          "cloudwatch:GetMetricStatistics",
          "cloudwatch:ListMetrics"
        ]
        Resource = "*"
      },
      {
        Sid    = "AutoScalingPermissions"
        Effect = "Allow"
        Action = [
          "application-autoscaling:DescribeScalableTargets"
        ]
        Resource = "*"
      },
      {
        Sid    = "S3Permissions"
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject"
        ]
        Resource = "arn:aws:s3:::${local.s3_bucket_name}/*"
      },
      {
        Sid    = "SecretsManagerPermissions"
        Effect = "Allow"
        Action = [
          "secretsmanager:GetSecretValue"
        ]
        Resource = "arn:aws:secretsmanager:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:secret:${var.smtp_secret_name}*"
      },
      {
        Sid    = "SESPermissions"
        Effect = "Allow"
        Action = [
          "ses:SendRawEmail"
        ]
        Resource = "*"
      },
      {
        Sid    = "SNSPermissions"
        Effect = "Allow"
        Action = [
          "sns:Publish"
        ]
        Resource = var.sns_topic_arn != "" ? var.sns_topic_arn : "arn:aws:sns:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:*"
      },
      {
        Sid    = "CloudWatchLogsPermissions"
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:*"
      }
    ]
  })
}

# -----------------------------------------------------
# Lambda Function
# -----------------------------------------------------

locals {
  s3_bucket_name = var.create_s3_bucket ? aws_s3_bucket.reports[0].bucket : var.s3_bucket_name
}

data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = "${path.module}/../../src"
  output_path = "${path.module}/lambda.zip"
}

resource "aws_lambda_function" "report" {
  filename         = data.archive_file.lambda.output_path
  function_name    = var.function_name
  role             = aws_iam_role.lambda.arn
  handler          = "lambda_function.handler"
  source_code_hash = data.archive_file.lambda.output_base64sha256
  runtime          = "python3.11"
  timeout          = var.lambda_timeout
  memory_size      = var.lambda_memory

  environment {
    variables = {
      S3_BUCKET          = local.s3_bucket_name
      S3_PREFIX          = var.s3_prefix
      AWS_REGION         = var.aws_region
      REPORT_FREQUENCY   = var.report_frequency
      THRESHOLD_WARNING  = tostring(var.threshold_warning)
      THRESHOLD_CRITICAL = tostring(var.threshold_critical)
      ENABLE_EMAIL       = tostring(var.enable_email)
      ENABLE_SNS         = tostring(var.enable_sns)
      SNS_TOPIC_ARN      = var.sns_topic_arn
    }
  }

  layers = var.lambda_layers

  tags = {
    Name = var.function_name
  }
}

# Lambda Layer for dependencies (optional)
resource "aws_lambda_layer_version" "dependencies" {
  count               = var.create_lambda_layer ? 1 : 0
  filename            = "${path.module}/layer.zip"
  layer_name          = "${var.function_name}-dependencies"
  compatible_runtimes = ["python3.11"]
  description         = "Dependencies for AWS Utilization Report"
}

# -----------------------------------------------------
# CloudWatch Log Group
# -----------------------------------------------------

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${var.function_name}"
  retention_in_days = var.log_retention_days
}

# -----------------------------------------------------
# EventBridge Schedule
# -----------------------------------------------------

resource "aws_cloudwatch_event_rule" "schedule" {
  name                = "${var.function_name}-schedule"
  description         = "Schedule for AWS Utilization Report"
  schedule_expression = var.schedule_expression

  tags = {
    Name = "${var.function_name}-schedule"
  }
}

resource "aws_cloudwatch_event_target" "lambda" {
  rule      = aws_cloudwatch_event_rule.schedule.name
  target_id = "lambda"
  arn       = aws_lambda_function.report.arn
}

resource "aws_lambda_permission" "eventbridge" {
  statement_id  = "AllowEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.report.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.schedule.arn
}

# -----------------------------------------------------
# SNS Topic (optional)
# -----------------------------------------------------

resource "aws_sns_topic" "alerts" {
  count = var.create_sns_topic ? 1 : 0
  name  = "${var.function_name}-alerts"

  tags = {
    Name = "${var.function_name}-alerts"
  }
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.create_sns_topic && length(var.email_recipients) > 0 ? length(var.email_recipients) : 0
  topic_arn = aws_sns_topic.alerts[0].arn
  protocol  = "email"
  endpoint  = var.email_recipients[count.index]
}
