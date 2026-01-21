# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Future features will be listed here

## [1.0.0] - 2025-01-20

### Added
- Initial public release
- EC2 instance metrics collection
  - CPU utilization (average, minimum, maximum)
  - Memory utilization (average, minimum, maximum)
  - Disk usage (GB and percentage)
  - Support for both Linux and Windows instances
- RDS instance metrics collection
  - CPU utilization
  - Freeable memory
  - Storage usage
- ECS service metrics collection
  - CPU utilization
  - Memory utilization
  - Task counts (min, max, running)
- Customizable configuration via YAML file
- Environment variable overrides
- Configurable thresholds for warning (50%) and critical (70%) highlighting
- Configurable report frequency (daily, weekly, monthly)
- Email notifications via AWS SES/SMTP
- SNS notifications support
- Excel report generation with color-coded thresholds
- Infrastructure as Code templates
  - Terraform modules
  - AWS SAM/CloudFormation templates
- Docker container support
- Local execution script for testing
- GitHub Actions CI/CD workflows

### Security
- IAM least-privilege permissions
- Secrets Manager integration for SMTP credentials
- S3 bucket encryption enabled by default

---

## Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0.0 | 2025-01-20 | Initial public release |

---

## Upgrade Guide

### Upgrading to 1.0.0

This is the initial release. No upgrade steps required.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on how to contribute to this project.
