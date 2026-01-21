# Setup Guide

This guide walks you through setting up the AWS Utilization Report in your environment.

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Quick Start](#quick-start)
3. [Configuration](#configuration)
4. [Deployment Methods](#deployment-methods)
5. [Post-Deployment](#post-deployment)
6. [Troubleshooting](#troubleshooting)

---

## Prerequisites

### Required

- **AWS Account** with appropriate permissions
- **Python 3.9+** (for local testing)
- **AWS CLI** configured with credentials

### Optional

- **Terraform 1.0+** (for Terraform deployment)
- **AWS SAM CLI** (for CloudFormation deployment)
- **Docker** (for container deployment)

### AWS Services Used

Ensure you have access to these services:
- EC2 (read)
- RDS (read)
- ECS (read)
- CloudWatch (read)
- S3 (read/write)
- Secrets Manager (read)
- SES (send)
- SNS (publish)
- Lambda (for serverless deployment)

---

## Quick Start

### 1. Clone the Repository

```bash
git clone https://github.com/p05-cloud/aws-utilization-report.git
cd aws-utilization-report
```

### 2. Install Dependencies

```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure

```bash
cp config/config.example.yaml config/config.yaml
# Edit config/config.yaml with your settings
```

### 4. Test Locally

```bash
python scripts/run_local.py --dry-run --output-dir ./reports
```

### 5. Deploy

```bash
# Using Terraform
cd infrastructure/terraform
terraform init
terraform apply

# Or using SAM
cd infrastructure/cloudformation
sam build && sam deploy --guided
```

---

## Configuration

### Configuration File

Create `config/config.yaml` from the example:

```yaml
# Report Settings
report:
  name: "AWS Utilization Report"
  frequency: "weekly"        # daily, weekly, monthly
  timezone: "UTC"
  services:
    ec2: true
    rds: true
    ecs: true

# Threshold Settings
thresholds:
  warning: 50               # Orange highlight (%)
  critical: 70              # Red highlight (%)

# AWS Settings
aws:
  region: "us-east-1"
  s3_bucket: "my-reports-bucket"
  s3_prefix: "utilization-reports/"

# Notifications
notifications:
  email:
    enabled: true
    smtp_host: "email-smtp.us-east-1.amazonaws.com"
    smtp_port: 587
    sender: "reports@yourdomain.com"
    recipients:
      - "team@yourdomain.com"
    secrets_manager_key: "utilization-report-smtp"
  
  sns:
    enabled: false
    topic_arn: ""
```

### Environment Variables

Override config with environment variables:

| Variable | Description |
|----------|-------------|
| `CONFIG_PATH` | Path to config file |
| `AWS_REGION` | AWS region |
| `S3_BUCKET` | S3 bucket name |
| `S3_PREFIX` | S3 key prefix |
| `REPORT_FREQUENCY` | daily/weekly/monthly |
| `THRESHOLD_WARNING` | Warning threshold % |
| `THRESHOLD_CRITICAL` | Critical threshold % |
| `ENABLE_EMAIL` | Enable email (true/false) |
| `ENABLE_SNS` | Enable SNS (true/false) |
| `SNS_TOPIC_ARN` | SNS topic ARN |

---

## Deployment Methods

### Method 1: Terraform (Recommended)

#### Step 1: Configure Variables

```bash
cd infrastructure/terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars
```

#### Step 2: Initialize and Apply

```bash
terraform init
terraform plan
terraform apply
```

#### Step 3: Verify

```bash
# Get outputs
terraform output

# Test invoke
aws lambda invoke \
  --function-name aws-utilization-report \
  --region us-east-1 \
  response.json
```

---

### Method 2: AWS SAM/CloudFormation

#### Step 1: Configure

```bash
cd infrastructure/cloudformation
cp samconfig.toml.example samconfig.toml
# Edit samconfig.toml
```

#### Step 2: Build and Deploy

```bash
sam build
sam deploy --guided
```

#### Step 3: Verify

```bash
# List stack outputs
aws cloudformation describe-stacks \
  --stack-name aws-utilization-report \
  --query 'Stacks[0].Outputs'
```

---

### Method 3: Docker

#### Step 1: Build Image

```bash
cd docker
docker build -t aws-utilization-report:latest -f Dockerfile ..
```

#### Step 2: Run Locally

```bash
docker run \
  -v ~/.aws:/root/.aws:ro \
  -e S3_BUCKET=my-bucket \
  -e AWS_REGION=us-east-1 \
  aws-utilization-report:latest
```

#### Step 3: Push to ECR

```bash
# Create ECR repository
aws ecr create-repository --repository-name aws-utilization-report

# Login
aws ecr get-login-password | docker login --username AWS --password-stdin <account>.dkr.ecr.<region>.amazonaws.com

# Tag and push
docker tag aws-utilization-report:latest <account>.dkr.ecr.<region>.amazonaws.com/aws-utilization-report:latest
docker push <account>.dkr.ecr.<region>.amazonaws.com/aws-utilization-report:latest
```

---

## Post-Deployment

### 1. Create SMTP Secret

Store SMTP credentials in Secrets Manager:

```bash
aws secretsmanager create-secret \
  --name utilization-report-smtp \
  --secret-string '{"smtp_username":"AKIAIOSFODNN7EXAMPLE","smtp_password":"wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"}'
```

### 2. Verify SES Sender

If using SES, verify your sender email/domain:

```bash
# Verify email
aws ses verify-email-identity --email-address reports@yourdomain.com

# Or verify domain (recommended for production)
aws ses verify-domain-identity --domain yourdomain.com
```

### 3. Create S3 Bucket (if not using IaC)

```bash
aws s3 mb s3://my-utilization-reports-bucket --region us-east-1

# Enable versioning
aws s3api put-bucket-versioning \
  --bucket my-utilization-reports-bucket \
  --versioning-configuration Status=Enabled
```

### 4. Test the Function

```bash
# Invoke manually
aws lambda invoke \
  --function-name aws-utilization-report \
  --region us-east-1 \
  --log-type Tail \
  response.json

# Check logs
aws logs tail /aws/lambda/aws-utilization-report --follow
```

### 5. Verify Report

```bash
# List reports in S3
aws s3 ls s3://my-bucket/utilization-reports/

# Download latest report
aws s3 cp s3://my-bucket/utilization-reports/AWS-Utilization-Report-latest.xlsx ./
```

---

## Troubleshooting

### Issue: Lambda Timeout

**Symptoms:** Function times out before completing

**Solutions:**
1. Increase Lambda timeout (max 900s)
2. Increase Lambda memory (improves CPU)
3. Reduce report frequency
4. Check for API throttling

```bash
# Update Lambda configuration
aws lambda update-function-configuration \
  --function-name aws-utilization-report \
  --timeout 900 \
  --memory-size 1024
```

### Issue: Missing Disk Metrics

**Symptoms:** Disk columns show N/A

**Cause:** CloudWatch Agent not installed or configured

**Solution:**
1. Install CloudWatch Agent on EC2 instances
2. Configure disk metrics collection

```json
// CloudWatch Agent config excerpt
{
  "metrics": {
    "metrics_collected": {
      "disk": {
        "measurement": ["used_percent", "used", "free"],
        "resources": ["*"]
      }
    }
  }
}
```

### Issue: Email Not Sending

**Symptoms:** No email received

**Checks:**
1. Verify SMTP secret exists and is correct
2. Check SES sending limits
3. Verify sender email/domain is verified
4. Check Lambda CloudWatch logs for errors

```bash
# Test SMTP credentials
aws secretsmanager get-secret-value \
  --secret-id utilization-report-smtp \
  --query 'SecretString'
```

### Issue: Access Denied

**Symptoms:** AccessDenied errors in logs

**Solution:** Verify IAM role has required permissions

```bash
# Check Lambda role
aws lambda get-function-configuration \
  --function-name aws-utilization-report \
  --query 'Role'

# Attach missing policies
aws iam attach-role-policy \
  --role-name aws-utilization-report-role \
  --policy-arn arn:aws:iam::aws:policy/ReadOnlyAccess
```

### Issue: Windows Metrics Missing

**Symptoms:** Windows servers show no memory/disk metrics

**Cause:** Windows uses different metric namespaces

**Solution:** Ensure CloudWatch Agent is configured for Windows:

```json
{
  "metrics": {
    "namespace": "CWAgent",
    "metrics_collected": {
      "LogicalDisk": {
        "measurement": ["% Free Space"],
        "resources": ["*"]
      },
      "Memory": {
        "measurement": ["% Committed Bytes In Use"]
      }
    }
  }
}
```

---

## Getting Help

- **Issues:** [GitHub Issues](https://github.com/p05-cloud/aws-utilization-report/issues)
- **Email:** pushpakpatil.cloud@gmail.com
- **Documentation:** [docs/](./docs/)
