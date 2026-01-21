# AWS Utilization Report - Docker Image
# ======================================
# Multi-stage build for optimized image size

FROM python:3.11-slim as builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Production image
FROM python:3.11-slim

LABEL maintainer="p05-cloud <pushpakpatil.cloud@gmail.com>"
LABEL description="AWS Utilization Report Generator"
LABEL version="1.0.0"

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /root/.local /root/.local

# Make sure scripts in .local are usable
ENV PATH=/root/.local/bin:$PATH

# Copy application code
COPY src/ ./src/
COPY config/ ./config/
COPY scripts/ ./scripts/

# Set default environment variables
ENV CONFIG_PATH=/app/config/config.yaml
ENV PYTHONUNBUFFERED=1

# Create non-root user for security (optional, uncomment if needed)
# RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
# USER appuser

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import boto3; print('OK')" || exit 1

# Default command
ENTRYPOINT ["python", "-m", "src.lambda_function"]

# Alternative: Use the local run script
# ENTRYPOINT ["python", "scripts/run_local.py"]
