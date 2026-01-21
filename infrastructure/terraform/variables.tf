# AWS Utilization Report - Terraform Variables
# =============================================

# -----------------------------------------------------
# General Settings
# -----------------------------------------------------

variable "aws_region" {
  description = "AWS region for deployment"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name (e.g., dev, staging, prod)"
  type        = string
  default     = "prod"
}

variable "function_name" {
  description = "Name of the Lambda function"
  type        = string
  default     = "aws-utilization-report"
}

# -----------------------------------------------------
# S3 Settings
# -----------------------------------------------------

variable "create_s3_bucket" {
  description = "Whether to create a new S3 bucket"
  type        = bool
  default     = true
}

variable "s3_bucket_name" {
  description = "Name of the S3 bucket for reports"
  type        = string
}

variable "s3_prefix" {
  description = "S3 prefix/folder for reports"
  type        = string
  default     = "utilization-reports/"
}

variable "report_retention_days" {
  description = "Number of days to retain reports in S3"
  type        = number
  default     = 90
}

# -----------------------------------------------------
# Lambda Settings
# -----------------------------------------------------

variable "lambda_timeout" {
  description = "Lambda function timeout in seconds"
  type        = number
  default     = 900  # 15 minutes
}

variable "lambda_memory" {
  description = "Lambda function memory in MB"
  type        = number
  default     = 512
}

variable "lambda_layers" {
  description = "List of Lambda layer ARNs to attach"
  type        = list(string)
  default     = []
}

variable "create_lambda_layer" {
  description = "Whether to create a Lambda layer for dependencies"
  type        = bool
  default     = false
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days"
  type        = number
  default     = 30
}

# -----------------------------------------------------
# Report Settings
# -----------------------------------------------------

variable "report_frequency" {
  description = "Report frequency: daily, weekly, or monthly"
  type        = string
  default     = "weekly"

  validation {
    condition     = contains(["daily", "weekly", "monthly"], var.report_frequency)
    error_message = "Report frequency must be one of: daily, weekly, monthly."
  }
}

variable "threshold_warning" {
  description = "Warning threshold percentage (orange highlight)"
  type        = number
  default     = 50

  validation {
    condition     = var.threshold_warning >= 0 && var.threshold_warning <= 100
    error_message = "Warning threshold must be between 0 and 100."
  }
}

variable "threshold_critical" {
  description = "Critical threshold percentage (red highlight)"
  type        = number
  default     = 70

  validation {
    condition     = var.threshold_critical >= 0 && var.threshold_critical <= 100
    error_message = "Critical threshold must be between 0 and 100."
  }
}

# -----------------------------------------------------
# Schedule Settings
# -----------------------------------------------------

variable "schedule_expression" {
  description = "EventBridge schedule expression (cron or rate)"
  type        = string
  default     = "cron(0 6 ? * MON *)"  # Every Monday at 6 AM UTC

  # Examples:
  # "cron(0 6 ? * MON *)"    - Every Monday at 6 AM UTC
  # "cron(0 8 * * ? *)"      - Every day at 8 AM UTC
  # "cron(0 6 1 * ? *)"      - First day of every month at 6 AM UTC
  # "rate(7 days)"           - Every 7 days
}

# -----------------------------------------------------
# Notification Settings
# -----------------------------------------------------

variable "enable_email" {
  description = "Enable email notifications"
  type        = bool
  default     = true
}

variable "enable_sns" {
  description = "Enable SNS notifications"
  type        = bool
  default     = false
}

variable "create_sns_topic" {
  description = "Whether to create a new SNS topic"
  type        = bool
  default     = false
}

variable "sns_topic_arn" {
  description = "ARN of existing SNS topic (if not creating new)"
  type        = string
  default     = ""
}

variable "email_recipients" {
  description = "List of email recipients for reports"
  type        = list(string)
  default     = []
}

variable "smtp_secret_name" {
  description = "Name of Secrets Manager secret containing SMTP credentials"
  type        = string
  default     = "utilization-report-smtp"
}
