# Contributing to AWS Utilization Report

Thank you for your interest in contributing to this project! This document provides guidelines and instructions for contributing.

## Table of Contents

- [Code of Conduct](#code-of-conduct)
- [Getting Started](#getting-started)
- [Development Setup](#development-setup)
- [Making Changes](#making-changes)
- [Pull Request Process](#pull-request-process)
- [Coding Standards](#coding-standards)
- [Testing](#testing)

## Code of Conduct

This project adheres to a Code of Conduct. By participating, you are expected to uphold this code. Please be respectful and inclusive in all interactions.

## Getting Started

1. **Fork the repository** on GitHub
2. **Clone your fork** locally:
   ```bash
   git clone https://github.com/YOUR-USERNAME/aws-utilization-report.git
   cd aws-utilization-report
   ```
3. **Add the upstream remote**:
   ```bash
   git remote add upstream https://github.com/p05-cloud/aws-utilization-report.git
   ```

## Development Setup

### Prerequisites

- Python 3.9 or higher
- AWS CLI configured with appropriate credentials
- Docker (optional, for container testing)
- Terraform (optional, for IaC development)

### Install Dependencies

```bash
# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install development dependencies
pip install -r requirements-dev.txt

# Copy example configuration
cp config/config.example.yaml config/config.yaml
```

### Running Locally

```bash
# Run the report generator locally
python scripts/run_local.py --dry-run --output-dir ./reports

# Run with specific options
python scripts/run_local.py --frequency daily --no-email --verbose
```

## Making Changes

### Branch Naming

Use descriptive branch names:
- `feature/add-lambda-support` - New features
- `fix/memory-leak-issue` - Bug fixes
- `docs/update-readme` - Documentation updates
- `refactor/improve-metrics-collection` - Code refactoring

### Commit Messages

Follow conventional commit format:
```
type(scope): description

[optional body]

[optional footer]
```

Types:
- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation
- `style`: Formatting, missing semicolons, etc.
- `refactor`: Code refactoring
- `test`: Adding tests
- `chore`: Maintenance tasks

Example:
```
feat(ec2): add support for spot instance metrics

Added collection of spot instance pricing metrics
and interruption warnings to the EC2 sheet.

Closes #123
```

## Pull Request Process

1. **Update your fork**:
   ```bash
   git fetch upstream
   git checkout main
   git merge upstream/main
   ```

2. **Create a feature branch**:
   ```bash
   git checkout -b feature/your-feature-name
   ```

3. **Make your changes** and commit them

4. **Run tests and linting**:
   ```bash
   # Run tests
   pytest tests/ -v

   # Run linting
   flake8 src/ tests/
   black --check src/ tests/
   isort --check-only src/ tests/
   ```

5. **Push to your fork**:
   ```bash
   git push origin feature/your-feature-name
   ```

6. **Create a Pull Request** on GitHub

### PR Requirements

- [ ] Tests pass
- [ ] Code follows project style guidelines
- [ ] Documentation updated (if applicable)
- [ ] No secrets or sensitive data included
- [ ] Meaningful commit messages
- [ ] PR description explains the changes

## Coding Standards

### Python Style Guide

- Follow PEP 8 guidelines
- Use type hints where appropriate
- Maximum line length: 120 characters
- Use descriptive variable and function names

### Code Formatting

We use the following tools:
- **Black** for code formatting
- **isort** for import sorting
- **flake8** for linting

Format your code before committing:
```bash
black src/ tests/
isort src/ tests/
```

### Documentation

- Add docstrings to all public functions and classes
- Use Google-style docstrings
- Update README.md for user-facing changes

Example docstring:
```python
def get_metric_for_window(
    namespace: str,
    metric_name: str,
    dimensions: List[dict],
    start_time: datetime,
    end_time: datetime
) -> Optional[Dict[str, float]]:
    """
    Get CloudWatch metric statistics for a time window.

    Args:
        namespace: CloudWatch namespace (e.g., 'AWS/EC2')
        metric_name: Name of the metric
        dimensions: List of dimension dictionaries
        start_time: Start of the time window
        end_time: End of the time window

    Returns:
        Dictionary with Average, Minimum, Maximum values,
        or None if no data available.

    Raises:
        ClientError: If CloudWatch API call fails.
    """
```

## Testing

### Running Tests

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=src --cov-report=html

# Run specific test file
pytest tests/test_metrics.py -v

# Run specific test function
pytest tests/test_metrics.py::test_ec2_metrics -v
```

### Writing Tests

- Place tests in the `tests/` directory
- Use descriptive test names
- Mock AWS API calls using `moto` or `pytest-mock`
- Test both success and failure cases

Example test:
```python
import pytest
from moto import mock_ec2
from src.lambda_function import get_ebs_volumes_for_instances

@mock_ec2
def test_get_ebs_volumes_empty_list():
    """Test that empty instance list returns empty volume map."""
    result = get_ebs_volumes_for_instances([])
    assert result == {}

@mock_ec2
def test_get_ebs_volumes_returns_volumes():
    """Test that volumes are correctly mapped to instances."""
    # Setup mock EC2 resources
    # ...
    result = get_ebs_volumes_for_instances(['i-1234567890abcdef0'])
    assert 'i-1234567890abcdef0' in result
```

## Questions?

If you have questions, please:
1. Check existing issues and documentation
2. Open a new issue with the question label
3. Contact the maintainer at pushpakpatil.cloud@gmail.com

Thank you for contributing! 🎉
