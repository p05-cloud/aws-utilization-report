#!/usr/bin/env python3
"""
Local execution script for AWS Utilization Report.

This script allows you to run the report generator locally for testing
without deploying to Lambda.

Usage:
    python scripts/run_local.py
    python scripts/run_local.py --config path/to/config.yaml
    python scripts/run_local.py --frequency daily
    python scripts/run_local.py --dry-run
"""

import argparse
import os
import sys

# Add src directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


def main():
    parser = argparse.ArgumentParser(
        description='Run AWS Utilization Report locally',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                              # Run with default config
  %(prog)s --config my-config.yaml      # Run with custom config
  %(prog)s --frequency daily            # Override report frequency
  %(prog)s --dry-run                    # Generate report but don't upload/notify
  %(prog)s --output-dir ./reports       # Save report locally
        """
    )
    
    parser.add_argument(
        '--config', '-c',
        default='config/config.yaml',
        help='Path to configuration file (default: config/config.yaml)'
    )
    
    parser.add_argument(
        '--frequency', '-f',
        choices=['daily', 'weekly', 'monthly'],
        help='Override report frequency from config'
    )
    
    parser.add_argument(
        '--dry-run', '-n',
        action='store_true',
        help='Generate report but skip upload and notifications'
    )
    
    parser.add_argument(
        '--output-dir', '-o',
        help='Save report to local directory instead of S3'
    )
    
    parser.add_argument(
        '--no-email',
        action='store_true',
        help='Disable email notifications'
    )
    
    parser.add_argument(
        '--no-sns',
        action='store_true',
        help='Disable SNS notifications'
    )
    
    parser.add_argument(
        '--region', '-r',
        help='Override AWS region'
    )
    
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose output'
    )
    
    args = parser.parse_args()
    
    # Set environment variables based on arguments
    os.environ['CONFIG_PATH'] = args.config
    
    if args.frequency:
        os.environ['REPORT_FREQUENCY'] = args.frequency
    
    if args.no_email:
        os.environ['ENABLE_EMAIL'] = 'false'
    
    if args.no_sns:
        os.environ['ENABLE_SNS'] = 'false'
    
    if args.region:
        os.environ['AWS_REGION'] = args.region
    
    # Import after setting environment variables
    from lambda_function import handler, CONFIG, get_date_windows, Workbook
    from lambda_function import build_ec2_sheet, build_rds_sheet, build_ecs_sheet
    from lambda_function import TIMEZONE
    from datetime import datetime
    import pytz
    
    if args.verbose:
        print("Configuration loaded:")
        print(f"  Report Name: {CONFIG['report']['name']}")
        print(f"  Frequency: {CONFIG['report']['frequency']}")
        print(f"  Region: {CONFIG['aws']['region']}")
        print(f"  S3 Bucket: {CONFIG['aws']['s3_bucket']}")
        print(f"  Thresholds: Warning={CONFIG['thresholds']['warning']}%, Critical={CONFIG['thresholds']['critical']}%")
        print()
    
    if args.dry_run or args.output_dir:
        # Custom execution for dry-run or local output
        print("=" * 60)
        print(f"Starting {CONFIG['report']['name']} (Local Mode)")
        print("=" * 60)
        
        start_time = datetime.now()
        frequency = CONFIG["report"]["frequency"]
        windows = get_date_windows(frequency)
        
        start = windows[0][0].astimezone(TIMEZONE).date()
        end = windows[-1][0].astimezone(TIMEZONE).date()
        date_range_str = f"{start} to {end}"
        slug = f"{start}_to_{end}"
        
        wb = Workbook()
        
        services = CONFIG["report"]["services"]
        
        if services.get("ec2", True):
            print("\n[1/3] Building EC2 sheet...")
            build_ec2_sheet(wb, windows)
        
        if services.get("rds", True):
            print("\n[2/3] Building RDS sheet...")
            build_rds_sheet(wb, windows)
        
        if services.get("ecs", True):
            print("\n[3/3] Building ECS sheet...")
            build_ecs_sheet(wb, windows)
        
        # Save locally
        if args.output_dir:
            os.makedirs(args.output_dir, exist_ok=True)
            filename = f"{CONFIG['report']['name'].replace(' ', '-')}-{slug}.xlsx"
            output_path = os.path.join(args.output_dir, filename)
            wb.save(output_path)
            print(f"\nReport saved to: {output_path}")
        else:
            filename = f"{CONFIG['report']['name'].replace(' ', '-')}-{slug}.xlsx"
            wb.save(filename)
            print(f"\nReport saved to: {filename}")
        
        total_time = (datetime.now() - start_time).seconds
        print(f"\n{'=' * 60}")
        print(f"COMPLETE! Total time: {total_time}s")
        print(f"{'=' * 60}")
        
    else:
        # Full execution through handler
        result = handler({}, None)
        print(f"\nResult: {result}")


if __name__ == '__main__':
    main()
