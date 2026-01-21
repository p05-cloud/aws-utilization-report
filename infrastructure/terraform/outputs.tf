# AWS Utilization Report - Terraform Outputs
# ===========================================

output "lambda_function_name" {
  description = "Name of the Lambda function"
  value       = aws_lambda_function.report.function_name
}

output "lambda_function_arn" {
  description = "ARN of the Lambda function"
  value       = aws_lambda_function.report.arn
}

output "lambda_role_arn" {
  description = "ARN of the Lambda IAM role"
  value       = aws_iam_role.lambda.arn
}

output "s3_bucket_name" {
  description = "Name of the S3 bucket for reports"
  value       = local.s3_bucket_name
}

output "s3_bucket_arn" {
  description = "ARN of the S3 bucket"
  value       = var.create_s3_bucket ? aws_s3_bucket.reports[0].arn : "arn:aws:s3:::${var.s3_bucket_name}"
}

output "cloudwatch_log_group" {
  description = "CloudWatch log group name"
  value       = aws_cloudwatch_log_group.lambda.name
}

output "eventbridge_rule_arn" {
  description = "ARN of the EventBridge schedule rule"
  value       = aws_cloudwatch_event_rule.schedule.arn
}

output "sns_topic_arn" {
  description = "ARN of the SNS topic (if created)"
  value       = var.create_sns_topic ? aws_sns_topic.alerts[0].arn : var.sns_topic_arn
}

output "invoke_command" {
  description = "AWS CLI command to manually invoke the Lambda function"
  value       = "aws lambda invoke --function-name ${aws_lambda_function.report.function_name} --region ${var.aws_region} response.json"
}
