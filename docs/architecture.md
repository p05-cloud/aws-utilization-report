# Architecture Guide

This document describes the architecture of the AWS Utilization Report system.

## Overview

The AWS Utilization Report is a serverless application that collects metrics from AWS services and generates comprehensive Excel reports.

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          AWS UTILIZATION REPORT                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────────┐                                                            │
│  │ EventBridge │──── Scheduled Trigger (cron) ────┐                         │
│  │   Rule      │                                  │                         │
│  └─────────────┘                                  ▼                         │
│                                          ┌──────────────┐                   │
│                                          │    Lambda    │                   │
│                                          │   Function   │                   │
│                                          └──────┬───────┘                   │
│                                                 │                           │
│           ┌─────────────────────────────────────┼─────────────────────┐     │
│           │                                     │                     │     │
│           ▼                                     ▼                     ▼     │
│  ┌─────────────────┐                 ┌─────────────────┐    ┌─────────────┐ │
│  │   CloudWatch    │                 │   CloudWatch    │    │ CloudWatch  │ │
│  │   EC2 Metrics   │                 │   RDS Metrics   │    │ ECS Metrics │ │
│  │   - CPU         │                 │   - CPU         │    │ - CPU       │ │
│  │   - Memory      │                 │   - Memory      │    │ - Memory    │ │
│  │   - Disk        │                 │   - Storage     │    │ - Tasks     │ │
│  └─────────────────┘                 └─────────────────┘    └─────────────┘ │
│           │                                     │                     │     │
│           └─────────────────────────────────────┼─────────────────────┘     │
│                                                 │                           │
│                                                 ▼                           │
│                                    ┌────────────────────┐                   │
│                                    │  Report Generator  │                   │
│                                    │  (openpyxl)        │                   │
│                                    └──────────┬─────────┘                   │
│                                               │                             │
│                     ┌─────────────────────────┼─────────────────────┐       │
│                     │                         │                     │       │
│                     ▼                         ▼                     ▼       │
│            ┌─────────────┐           ┌─────────────┐       ┌─────────────┐  │
│            │     S3      │           │  SES/SMTP   │       │     SNS     │  │
│            │   Bucket    │           │    Email    │       │    Topic    │  │
│            │  (Reports)  │           │ Notification│       │ Notification│  │
│            └─────────────┘           └─────────────┘       └─────────────┘  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Components

### 1. Event Trigger

**EventBridge Rule**
- Triggers the Lambda function on a schedule
- Default: Every Monday at 6 AM UTC
- Configurable via `schedule_expression` parameter

### 2. Lambda Function

**Core Processing**
- Python 3.11 runtime
- Timeout: 15 minutes (900 seconds)
- Memory: 512 MB (configurable)

**Responsibilities:**
1. Load configuration from YAML/environment
2. Calculate date windows based on frequency
3. Collect metrics from CloudWatch
4. Generate Excel report
5. Upload to S3
6. Send notifications

### 3. Data Sources

**EC2 Metrics**
| Metric | Namespace | Statistics |
|--------|-----------|------------|
| CPU Utilization | AWS/EC2 | Avg, Min, Max |
| Memory Utilization | CWAgent | Avg, Min, Max |
| Disk Usage | CWAgent | Used GB, Used %, Free GB, Free % |

**RDS Metrics**
| Metric | Namespace | Statistics |
|--------|-----------|------------|
| CPU Utilization | AWS/RDS | Avg, Min, Max |
| Freeable Memory | AWS/RDS | Avg, Min, Max |
| Free Storage Space | AWS/RDS | Calculated |

**ECS Metrics**
| Metric | Namespace | Statistics |
|--------|-----------|------------|
| CPU Utilization | AWS/ECS | Max |
| Memory Utilization | AWS/ECS | Avg |
| Task Counts | ECS API | Min, Max, Running |

### 4. Output

**Excel Report Structure**
```
AWS-Utilization-Report.xlsx
├── EC2 Sheet
│   ├── Fixed columns (Name, ID, IP, State)
│   ├── CPU metrics (7 days × 3 stats)
│   ├── Memory metrics (7 days × 3 stats)
│   └── Disk metrics (per volume, 7 days × 4 metrics)
├── RDS Sheet
│   ├── Fixed columns (Identifier, Endpoint, Size)
│   ├── CPU metrics (7 days × 3 stats)
│   ├── Memory metrics (7 days × 3 stats)
│   └── Storage metrics (7 days × 2 metrics)
└── ECS Sheet
    ├── Fixed columns (Service Name)
    ├── CPU metrics (7 days × 1 stat)
    ├── Memory metrics (7 days × 1 stat)
    └── Task counts (7 days × 3 metrics)
```

## Data Flow

```
1. EventBridge triggers Lambda
         │
         ▼
2. Lambda loads configuration
         │
         ▼
3. Lambda queries EC2 API for instances
         │
         ▼
4. Lambda queries EBS API for volumes
         │
         ▼
5. Lambda queries CloudWatch for metrics
         │
         ▼
6. Lambda generates Excel workbook
         │
         ▼
7. Lambda uploads to S3
         │
         ▼
8. Lambda sends email via SES
         │
         ▼
9. Lambda publishes to SNS (optional)
```

## Security Architecture

### IAM Permissions

The Lambda function uses least-privilege IAM:

```
EC2: DescribeInstances, DescribeVolumes (read-only)
RDS: DescribeDBInstances (read-only)
ECS: ListClusters, ListServices, DescribeServices (read-only)
CloudWatch: GetMetricStatistics, ListMetrics (read-only)
S3: PutObject, GetObject (scoped to bucket)
Secrets Manager: GetSecretValue (scoped to secret)
SES: SendRawEmail
SNS: Publish (scoped to topic)
CloudWatch Logs: CreateLogGroup, CreateLogStream, PutLogEvents
```

### Secrets Management

SMTP credentials are stored in AWS Secrets Manager:

```json
{
  "smtp_username": "AKIA...",
  "smtp_password": "..."
}
```

### Data Protection

- S3 bucket encryption (AES-256)
- S3 bucket versioning enabled
- S3 public access blocked
- Report retention policy (configurable)

## Deployment Options

### Option 1: AWS Lambda (Recommended)

**Pros:**
- Serverless, no infrastructure to manage
- Pay-per-execution pricing
- Auto-scaling

**Cons:**
- 15-minute timeout limit
- Cold start latency

### Option 2: ECS/Fargate

**Pros:**
- No timeout limits
- Container-based consistency
- Supports larger workloads

**Cons:**
- Higher baseline cost
- More infrastructure to manage

### Option 3: Docker on EC2

**Pros:**
- Full control
- No container limitations

**Cons:**
- Requires EC2 management
- Higher cost for always-on instance

## Scaling Considerations

### Large Environments

For environments with 500+ instances:

1. **Increase Lambda memory** to 1024-2048 MB
2. **Extend timeout** to maximum (900s)
3. **Consider batch processing** for very large environments
4. **Use ECS/Fargate** for environments exceeding Lambda limits

### Multi-Region

For multi-region deployments:

1. Deploy Lambda in each region
2. Aggregate reports in a central S3 bucket
3. Use cross-region replication if needed

## Monitoring

### CloudWatch Metrics

Monitor these metrics for the Lambda function:

- `Invocations` - Number of executions
- `Duration` - Execution time
- `Errors` - Failed executions
- `Throttles` - Rate limiting events

### Alarms

Recommended CloudWatch alarms:

```yaml
- Alarm: ReportGenerationFailed
  Metric: Errors
  Threshold: >= 1
  Period: 1 hour

- Alarm: ReportGenerationSlow
  Metric: Duration
  Threshold: >= 600000 ms (10 min)
  Period: 1 execution
```

## Cost Estimation

### Lambda (Weekly Reports)

| Component | Monthly Cost |
|-----------|--------------|
| Lambda invocations | ~$0.01 |
| Lambda duration | ~$0.50 |
| CloudWatch API calls | ~$0.10 |
| S3 storage | ~$0.01 |
| SES emails | ~$0.10 |
| **Total** | **~$0.72/month** |

*Estimates based on 100 EC2 instances, 10 RDS instances, 20 ECS services*

## Troubleshooting

### Common Issues

1. **Timeout errors**
   - Increase Lambda memory
   - Reduce report frequency
   - Check for API throttling

2. **Missing metrics**
   - Verify CloudWatch Agent is installed
   - Check IAM permissions
   - Verify metric namespaces

3. **Email delivery failures**
   - Verify SES domain/email verification
   - Check SMTP credentials in Secrets Manager
   - Review SES sending limits
