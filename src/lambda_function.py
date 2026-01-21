"""
AWS Utilization Report Generator
================================
Automated infrastructure utilization reporting for EC2, RDS, and ECS services.

Author: p05-cloud
License: MIT
Repository: https://github.com/p05-cloud/aws-utilization-report
"""

import boto3
import json
import io
import os
import pytz
import smtplib
import yaml
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from email.mime.text import MIMEText
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from typing import Dict, List, Optional, Any

# ---------- CONFIGURATION LOADER ----------

def load_config() -> Dict[str, Any]:
    """Load configuration from YAML file or environment variables."""
    config_path = os.environ.get("CONFIG_PATH", "config/config.yaml")
    
    # Default configuration
    config = {
        "report": {
            "name": "AWS Utilization Report",
            "frequency": "weekly",
            "timezone": "UTC",
            "services": {"ec2": True, "rds": True, "ecs": True}
        },
        "thresholds": {
            "warning": 50,
            "critical": 70
        },
        "aws": {
            "region": "us-east-1",
            "s3_bucket": "",
            "s3_prefix": "utilization-reports/"
        },
        "notifications": {
            "email": {"enabled": False},
            "sns": {"enabled": False}
        }
    }
    
    # Load from YAML if exists
    if os.path.exists(config_path):
        with open(config_path, "r") as f:
            file_config = yaml.safe_load(f)
            if file_config:
                deep_merge(config, file_config)
    
    # Override with environment variables
    env_overrides = {
        "aws.region": os.environ.get("AWS_REGION"),
        "aws.s3_bucket": os.environ.get("S3_BUCKET"),
        "aws.s3_prefix": os.environ.get("S3_PREFIX"),
        "report.frequency": os.environ.get("REPORT_FREQUENCY"),
        "report.timezone": os.environ.get("REPORT_TIMEZONE"),
        "thresholds.warning": os.environ.get("THRESHOLD_WARNING"),
        "thresholds.critical": os.environ.get("THRESHOLD_CRITICAL"),
        "notifications.email.enabled": os.environ.get("ENABLE_EMAIL"),
        "notifications.sns.enabled": os.environ.get("ENABLE_SNS"),
        "notifications.sns.topic_arn": os.environ.get("SNS_TOPIC_ARN"),
    }
    
    for key, value in env_overrides.items():
        if value is not None:
            set_nested(config, key, parse_value(value))
    
    return config


def deep_merge(base: dict, override: dict) -> dict:
    """Deep merge two dictionaries."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def set_nested(d: dict, key: str, value: Any) -> None:
    """Set a nested dictionary value using dot notation."""
    keys = key.split(".")
    for k in keys[:-1]:
        d = d.setdefault(k, {})
    d[keys[-1]] = value


def parse_value(value: str) -> Any:
    """Parse string value to appropriate type."""
    if value.lower() in ("true", "yes", "1"):
        return True
    if value.lower() in ("false", "no", "0"):
        return False
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


# ---------- GLOBAL CONFIG ----------
CONFIG = load_config()

# ---------- AWS CLIENTS ----------
def get_aws_clients(region: str = None):
    """Initialize AWS clients."""
    region = region or CONFIG["aws"]["region"]
    return {
        "ec2": boto3.client("ec2", region_name=region),
        "cloudwatch": boto3.client("cloudwatch", region_name=region),
        "s3": boto3.client("s3", region_name=region),
        "secretsmanager": boto3.client("secretsmanager", region_name=region),
        "rds": boto3.client("rds", region_name=region),
        "ecs": boto3.client("ecs", region_name=region),
        "autoscaling": boto3.client("application-autoscaling", region_name=region),
        "sns": boto3.client("sns", region_name=region),
    }


# Initialize clients
CLIENTS = get_aws_clients()
TIMEZONE = pytz.timezone(CONFIG["report"].get("timezone", "UTC"))

# ---------- STYLES ----------
CPU_FILL = PatternFill(start_color="B7D7F7", end_color="B7D7F7", fill_type="solid")
MEM_FILL = PatternFill(start_color="F7CFCF", end_color="F7CFCF", fill_type="solid")
DISK_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
STORAGE_FILL = PatternFill(start_color="FFFFCC", end_color="FFFFCC", fill_type="solid")
TOP_LEFT_FILL = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")

RED_FILL = PatternFill(start_color="FF0000", end_color="FF0000", fill_type="solid")
ORANGE_FILL = PatternFill(start_color="F8A15A", end_color="F8A15A", fill_type="solid")

HEADER_FONT = Font(bold=True)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
THIN_BORDER = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"), bottom=Side(style="thin")
)


# -----------------------------------------------------
# Date Window Calculation
# -----------------------------------------------------

def get_date_windows(frequency: str = "weekly") -> List[tuple]:
    """
    Get date windows based on report frequency.
    
    Args:
        frequency: 'daily', 'weekly', or 'monthly'
    
    Returns:
        List of (start_utc, end_utc, label) tuples
    """
    today = datetime.now(TIMEZONE)
    end = today.replace(hour=23, minute=59, second=59, microsecond=0)
    
    if frequency == "daily":
        days = 1
    elif frequency == "weekly":
        days = 7
    elif frequency == "monthly":
        days = 30
    else:
        days = 7
    
    windows = []
    for i in reversed(range(days)):
        day = end - timedelta(days=i)
        start = day.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day.replace(hour=23, minute=59, second=59, microsecond=0)
        
        windows.append((
            start.astimezone(pytz.utc),
            day_end.astimezone(pytz.utc),
            start.strftime("%-d-%b"),
        ))
    
    return windows


# -----------------------------------------------------
# CloudWatch Metric Helpers
# -----------------------------------------------------

def get_metric_for_window(
    namespace: str,
    metric_name: str,
    dimensions: List[dict],
    start_time: datetime,
    end_time: datetime,
    unit: str = None
) -> Optional[Dict[str, float]]:
    """Get metric with Min/Avg/Max statistics."""
    params = {
        "Namespace": namespace,
        "MetricName": metric_name,
        "Dimensions": dimensions,
        "StartTime": start_time,
        "EndTime": end_time,
        "Period": 86400,
        "Statistics": ["Average", "Minimum", "Maximum"],
    }
    if unit:
        params["Unit"] = unit
    
    try:
        resp = CLIENTS["cloudwatch"].get_metric_statistics(**params)
        dps = resp.get("Datapoints", [])
        if not dps:
            return None
        dp = max(dps, key=lambda x: x["Timestamp"])
        return {
            "Average": dp.get("Average"),
            "Minimum": dp.get("Minimum"),
            "Maximum": dp.get("Maximum"),
        }
    except Exception as e:
        print(f"Error fetching metric {metric_name}: {e}")
        return None


def get_metric_average_only(
    namespace: str,
    metric_name: str,
    dimensions: List[dict],
    start_time: datetime,
    end_time: datetime
) -> Optional[float]:
    """Get only Average statistic."""
    params = {
        "Namespace": namespace,
        "MetricName": metric_name,
        "Dimensions": dimensions,
        "StartTime": start_time,
        "EndTime": end_time,
        "Period": 86400,
        "Statistics": ["Average"],
    }
    
    try:
        resp = CLIENTS["cloudwatch"].get_metric_statistics(**params)
        dps = resp.get("Datapoints", [])
        if not dps:
            return None
        dp = max(dps, key=lambda x: x["Timestamp"])
        return dp.get("Average")
    except Exception:
        return None


# -----------------------------------------------------
# Excel Helpers
# -----------------------------------------------------

def auto_size(ws) -> None:
    """Auto-size columns based on content."""
    for col_idx in range(1, ws.max_column + 1):
        length = 0
        letter = get_column_letter(col_idx)
        for row in ws.iter_rows(min_row=1, max_row=ws.max_row,
                                min_col=col_idx, max_col=col_idx):
            for cell in row:
                if cell.value is not None:
                    length = max(length, len(str(cell.value)))
        ws.column_dimensions[letter].width = min(length + 2, 50)


def apply_threshold_color(cell, value: float, threshold_type: str, reference_value: float = None) -> None:
    """Apply color based on threshold configuration."""
    warning = CONFIG["thresholds"]["warning"]
    critical = CONFIG["thresholds"]["critical"]
    
    if threshold_type == "percent":
        check_value = value
    elif threshold_type == "storage_percent" and reference_value:
        check_value = (value / reference_value) * 100 if reference_value > 0 else 0
    else:
        return
    
    if check_value >= critical:
        cell.fill = RED_FILL
    elif check_value >= warning:
        cell.fill = ORANGE_FILL


# -----------------------------------------------------
# EBS Volume Lookup
# -----------------------------------------------------

def get_ebs_volumes_for_instances(instance_ids: List[str]) -> Dict[str, List[dict]]:
    """Get EBS volume information for all instances."""
    volume_map = {}
    
    if not instance_ids:
        return volume_map
    
    try:
        paginator = CLIENTS["ec2"].get_paginator("describe_volumes")
        for page in paginator.paginate(
            Filters=[{"Name": "attachment.instance-id", "Values": list(instance_ids)}]
        ):
            for vol in page.get("Volumes", []):
                for attachment in vol.get("Attachments", []):
                    inst_id = attachment.get("InstanceId")
                    if inst_id:
                        if inst_id not in volume_map:
                            volume_map[inst_id] = []
                        volume_map[inst_id].append({
                            "volume_id": vol.get("VolumeId", "N/A"),
                            "device": attachment.get("Device", "unknown"),
                            "size_gb": vol.get("Size", 0),
                        })
        
        for inst_id in volume_map:
            volume_map[inst_id].sort(key=lambda x: x["device"])
            
    except Exception as e:
        print(f"Error fetching EBS volumes: {e}")
    
    return volume_map


# -----------------------------------------------------
# CloudWatch Disk Metrics Discovery
# -----------------------------------------------------

def discover_cloudwatch_disk_dimensions() -> Dict[str, List[dict]]:
    """
    Discover all disk metrics with their full dimension sets.
    Supports both Linux and Windows instances.
    """
    disk_map = {}
    
    try:
        paginator = CLIENTS["cloudwatch"].get_paginator("list_metrics")
        
        # Linux disk metrics (CWAgent namespace)
        for page in paginator.paginate(Namespace="CWAgent", MetricName="disk_used_percent"):
            for metric in page.get("Metrics", []):
                dims = {d["Name"]: d["Value"] for d in metric.get("Dimensions", [])}
                instance_id = dims.get("InstanceId")
                
                if not instance_id:
                    continue
                
                if instance_id not in disk_map:
                    disk_map[instance_id] = []
                
                disk_map[instance_id].append({
                    "path": dims.get("path", ""),
                    "device": dims.get("device", ""),
                    "fstype": dims.get("fstype", ""),
                    "dimensions": metric.get("Dimensions", []),
                    "is_windows": False,
                })
        
        # Windows disk metrics (CWAgent namespace with LogicalDisk)
        for page in paginator.paginate(Namespace="CWAgent", MetricName="LogicalDisk % Free Space"):
            for metric in page.get("Metrics", []):
                dims = {d["Name"]: d["Value"] for d in metric.get("Dimensions", [])}
                instance_id = dims.get("InstanceId")
                
                if not instance_id:
                    continue
                
                drive_letter = dims.get("instance", "")
                
                if instance_id not in disk_map:
                    disk_map[instance_id] = []
                
                disk_map[instance_id].append({
                    "path": drive_letter,
                    "device": drive_letter,
                    "fstype": dims.get("objectname", ""),
                    "dimensions": metric.get("Dimensions", []),
                    "is_windows": True,
                })
        
        # Windows/Default namespace
        for page in paginator.paginate(Namespace="Windows/Default", MetricName="LogicalDisk % Free Space"):
            for metric in page.get("Metrics", []):
                dims = {d["Name"]: d["Value"] for d in metric.get("Dimensions", [])}
                instance_id = dims.get("InstanceId")
                
                if not instance_id:
                    continue
                
                drive_letter = dims.get("instance", dims.get("Instance", ""))
                
                if instance_id not in disk_map:
                    disk_map[instance_id] = []
                
                existing_drives = [d["path"] for d in disk_map[instance_id]]
                if drive_letter not in existing_drives:
                    disk_map[instance_id].append({
                        "path": drive_letter,
                        "device": drive_letter,
                        "fstype": dims.get("objectname", ""),
                        "dimensions": metric.get("Dimensions", []),
                        "is_windows": True,
                        "namespace": "Windows/Default",
                    })
                    
    except Exception as e:
        print(f"Discovery error: {e}")
    
    return disk_map


def match_ebs_to_cloudwatch(ebs_device: str, cw_disks: List[dict], is_windows: bool = False) -> Optional[dict]:
    """Match an EBS device to CloudWatch disk dimensions."""
    if not cw_disks:
        return None
    
    ebs_normalized = ebs_device.replace("/dev/", "").replace("sd", "xvd")
    
    if is_windows:
        for cw_disk in cw_disks:
            if cw_disk.get("is_windows", False):
                cw_path = cw_disk.get("path", "")
                if ("sda" in ebs_device or "xvda" in ebs_device) and cw_path.upper().startswith("C"):
                    return cw_disk
                if ("sdb" in ebs_device or "xvdb" in ebs_device) and cw_path.upper().startswith("D"):
                    return cw_disk
                if ("sdc" in ebs_device or "xvdc" in ebs_device) and cw_path.upper().startswith("E"):
                    return cw_disk
        
        windows_disks = [d for d in cw_disks if d.get("is_windows", False)]
        if len(windows_disks) == 1 and ("sda" in ebs_device or "xvda" in ebs_device):
            return windows_disks[0]
    
    for cw_disk in cw_disks:
        if cw_disk.get("is_windows", False):
            continue
        
        cw_device = cw_disk.get("device", "")
        cw_path = cw_disk.get("path", "")
        
        if ebs_normalized in cw_device or cw_device in ebs_normalized:
            return cw_disk
        
        if "sda" in ebs_device or "xvda" in ebs_device:
            if cw_path == "/" or "xvda" in cw_device or "nvme0n1" in cw_device:
                return cw_disk
        
        if "sdb" in ebs_device or "xvdb" in ebs_device:
            if "xvdb" in cw_device or "nvme1n1" in cw_device:
                return cw_disk
    
    linux_disks = [d for d in cw_disks if not d.get("is_windows", False)]
    if len(linux_disks) == 1 and ("sda" in ebs_device or "xvda" in ebs_device):
        return linux_disks[0]
    
    return None


def get_disk_used_free(cw_disk: dict, ebs_size_gb: float, start_time: datetime, end_time: datetime) -> Dict[str, Optional[float]]:
    """Get disk usage metrics (GB and percentage)."""
    result = {"used_gb": None, "free_gb": None, "used_pct": None, "free_pct": None}
    
    if not cw_disk:
        return result
    
    dimensions = cw_disk["dimensions"]
    is_windows = cw_disk.get("is_windows", False)
    namespace = cw_disk.get("namespace", "CWAgent")
    
    try:
        if is_windows:
            free_pct = get_metric_average_only(namespace, "LogicalDisk % Free Space", dimensions, start_time, end_time)
            if free_pct is not None:
                result["free_pct"] = free_pct
                result["used_pct"] = 100.0 - free_pct
                if ebs_size_gb:
                    result["free_gb"] = ebs_size_gb * (free_pct / 100.0)
                    result["used_gb"] = ebs_size_gb - result["free_gb"]
            
            if result["free_gb"] is None:
                free_mb = get_metric_average_only(namespace, "LogicalDisk Free Megabytes", dimensions, start_time, end_time)
                if free_mb is not None:
                    result["free_gb"] = free_mb / 1024.0
                    if ebs_size_gb:
                        result["used_gb"] = ebs_size_gb - result["free_gb"]
                        result["free_pct"] = (result["free_gb"] / ebs_size_gb) * 100.0
                        result["used_pct"] = 100.0 - result["free_pct"]
        else:
            used_bytes = get_metric_average_only("CWAgent", "disk_used", dimensions, start_time, end_time)
            if used_bytes is not None:
                result["used_gb"] = used_bytes / (1024 ** 3)
            
            free_bytes = get_metric_average_only("CWAgent", "disk_free", dimensions, start_time, end_time)
            if free_bytes is not None:
                result["free_gb"] = free_bytes / (1024 ** 3)
            
            used_percent = get_metric_average_only("CWAgent", "disk_used_percent", dimensions, start_time, end_time)
            if used_percent is not None:
                result["used_pct"] = used_percent
                result["free_pct"] = 100.0 - used_percent
                
                if result["used_gb"] is None and ebs_size_gb:
                    result["used_gb"] = ebs_size_gb * (used_percent / 100)
                if result["free_gb"] is None and ebs_size_gb:
                    result["free_gb"] = ebs_size_gb - (result["used_gb"] or 0)
            
            if result["used_pct"] is None and result["used_gb"] is not None and ebs_size_gb:
                result["used_pct"] = (result["used_gb"] / ebs_size_gb) * 100.0
                result["free_pct"] = 100.0 - result["used_pct"]
            
            if result["free_gb"] is None and result["used_gb"] is not None and ebs_size_gb:
                result["free_gb"] = ebs_size_gb - result["used_gb"]
                
    except Exception as e:
        print(f"Error getting disk metrics: {e}")
    
    return result


# -----------------------------------------------------
# EC2 Sheet Builder
# -----------------------------------------------------

def build_ec2_sheet(wb: Workbook, windows: List[tuple]) -> None:
    """Build the EC2 metrics sheet."""
    ws = wb.active
    ws.title = "EC2"
    
    fixed_cols = ["Application Name", "Instance ID", "Private IP", "State"]
    daily_metric_groups = [
        ("CPU_Average(%)", "cpu_avg", CPU_FILL, True, "percent"),
        ("CPU_Minimum(%)", "cpu_min", CPU_FILL, True, "percent"),
        ("CPU_Maximum(%)", "cpu_max", CPU_FILL, True, "percent"),
        ("Memory_Average(%)", "mem_avg", MEM_FILL, True, "percent"),
        ("Memory_Minimum(%)", "mem_min", MEM_FILL, True, "percent"),
        ("Memory_Maximum(%)", "mem_max", MEM_FILL, True, "percent"),
    ]
    disk_fixed_cols = ["Volume ID", "Device Name", "Disk Size(GB)"]
    disk_daily_groups = [
        ("Disk_Used(GB)", "disk_used_gb", DISK_FILL, True, "storage_percent"),
        ("Disk_Used(%)", "disk_used_pct", DISK_FILL, True, "percent"),
        ("Disk_Free(GB)", "disk_free_gb", DISK_FILL, False, None),
        ("Disk_Free(%)", "disk_free_pct", DISK_FILL, False, None),
    ]
    
    days = len(windows)
    
    # Build header row 1 (merged headers)
    col = 1
    for h in fixed_cols:
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.fill = TOP_LEFT_FILL
        cell.border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold in daily_metric_groups:
        start_col = col
        end_col = col + days - 1
        ws.merge_cells(start_row=1, start_column=start_col, end_row=1, end_column=end_col)
        cell = ws.cell(row=1, column=start_col, value=label)
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.fill = fill
        cell.border = THIN_BORDER
        for c in range(start_col, end_col + 1):
            ws.cell(row=1, column=c).border = THIN_BORDER
        col = end_col + 1
    
    for h in disk_fixed_cols:
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.fill = DISK_FILL
        cell.border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold in disk_daily_groups:
        start_col = col
        end_col = col + days - 1
        ws.merge_cells(start_row=1, start_column=start_col, end_row=1, end_column=end_col)
        cell = ws.cell(row=1, column=start_col, value=label)
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.fill = fill
        cell.border = THIN_BORDER
        for c in range(start_col, end_col + 1):
            ws.cell(row=1, column=c).border = THIN_BORDER
        col = end_col + 1
    
    # Build header row 2 (date labels)
    col = 1
    for _ in fixed_cols:
        cell = ws.cell(row=2, column=col, value="")
        cell.border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold in daily_metric_groups:
        for (st, en, dlabel) in windows:
            cell = ws.cell(row=2, column=col, value=dlabel)
            cell.font = HEADER_FONT
            cell.alignment = CENTER
            cell.border = THIN_BORDER
            col += 1
    
    for _ in disk_fixed_cols:
        cell = ws.cell(row=2, column=col, value="")
        cell.border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold in disk_daily_groups:
        for (st, en, dlabel) in windows:
            cell = ws.cell(row=2, column=col, value=dlabel)
            cell.font = HEADER_FONT
            cell.alignment = CENTER
            cell.border = THIN_BORDER
            col += 1
    
    ws.freeze_panes = ws.cell(row=3, column=len(fixed_cols) + 1)
    
    # Get instances
    instances = []
    paginator = CLIENTS["ec2"].get_paginator("describe_instances")
    for page in paginator.paginate(
        Filters=[{
            "Name": "instance-state-name",
            "Values": ["running", "stopped", "pending", "shutting-down", "terminated"],
        }]
    ):
        for r in page.get("Reservations", []):
            instances.extend(r.get("Instances", []))
    
    print(f"Found {len(instances)} EC2 instances")
    
    instance_ids = [inst.get("InstanceId") for inst in instances]
    ebs_volume_map = get_ebs_volumes_for_instances(instance_ids)
    cw_disk_map = discover_cloudwatch_disk_dimensions()
    
    for idx, inst in enumerate(instances):
        if (idx + 1) % 10 == 0:
            print(f"Processing EC2 instance {idx + 1}/{len(instances)}")
        
        name = next((t["Value"] for t in inst.get("Tags", []) if t["Key"] == "Name"), "N/A")
        instance_id = inst.get("InstanceId")
        private_ip = inst.get("PrivateIpAddress", "N/A")
        state = inst.get("State", {}).get("Name", "N/A")
        
        is_windows = inst.get("Platform") and str(inst.get("Platform")).lower().startswith("windows")
        
        if is_windows:
            mem_namespace = "Windows/Default"
            mem_metric = "MemoryUtilisation"
        else:
            mem_namespace = "CWAgent"
            mem_metric = "mem_used_percent"
        
        cpu_data = {"cpu_avg": [], "cpu_min": [], "cpu_max": []}
        mem_data = {"mem_avg": [], "mem_min": [], "mem_max": []}
        
        for (st, en, _lbl) in windows:
            cpu = get_metric_for_window(
                "AWS/EC2", "CPUUtilization",
                [{"Name": "InstanceId", "Value": instance_id}],
                st, en, unit="Percent"
            )
            if cpu:
                cpu_data["cpu_avg"].append(cpu.get("Average"))
                cpu_data["cpu_min"].append(cpu.get("Minimum"))
                cpu_data["cpu_max"].append(cpu.get("Maximum"))
            else:
                cpu_data["cpu_avg"].append(None)
                cpu_data["cpu_min"].append(None)
                cpu_data["cpu_max"].append(None)
            
            mem = get_metric_for_window(
                mem_namespace, mem_metric,
                [{"Name": "InstanceId", "Value": instance_id}],
                st, en, unit="Percent"
            )
            if mem:
                mem_data["mem_avg"].append(mem.get("Average"))
                mem_data["mem_min"].append(mem.get("Minimum"))
                mem_data["mem_max"].append(mem.get("Maximum"))
            else:
                mem_data["mem_avg"].append(None)
                mem_data["mem_min"].append(None)
                mem_data["mem_max"].append(None)
        
        ebs_volumes = ebs_volume_map.get(instance_id, [])
        cw_disks = cw_disk_map.get(instance_id, [])
        
        if not ebs_volumes:
            row_data = [name, instance_id, private_ip, state]
            for key in ["cpu_avg", "cpu_min", "cpu_max"]:
                row_data.extend(cpu_data[key])
            for key in ["mem_avg", "mem_min", "mem_max"]:
                row_data.extend(mem_data[key])
            row_data.extend(["N/A", "N/A", "N/A"])
            row_data.extend([None] * days * 4)
            
            ws.append(row_data)
            apply_ec2_row_formatting(ws, ws.max_row, fixed_cols, daily_metric_groups, disk_fixed_cols, disk_daily_groups, windows, None)
        else:
            for vol_idx, volume in enumerate(ebs_volumes):
                volume_id = volume["volume_id"]
                device_name = volume["device"]
                disk_size_gb = volume["size_gb"]
                
                cw_disk = match_ebs_to_cloudwatch(device_name, cw_disks, is_windows_instance=is_windows)
                
                disk_used_gb_daily = []
                disk_used_pct_daily = []
                disk_free_gb_daily = []
                disk_free_pct_daily = []
                
                for (st, en, _lbl) in windows:
                    metrics = get_disk_used_free(cw_disk, disk_size_gb, st, en)
                    disk_used_gb_daily.append(metrics["used_gb"])
                    disk_used_pct_daily.append(metrics["used_pct"])
                    disk_free_gb_daily.append(metrics["free_gb"])
                    disk_free_pct_daily.append(metrics["free_pct"])
                
                if vol_idx == 0:
                    row_data = [name, instance_id, private_ip, state]
                    for key in ["cpu_avg", "cpu_min", "cpu_max"]:
                        row_data.extend(cpu_data[key])
                    for key in ["mem_avg", "mem_min", "mem_max"]:
                        row_data.extend(mem_data[key])
                else:
                    row_data = [None, None, None, None]
                    row_data.extend([None] * (days * 6))
                
                row_data.extend([volume_id, device_name, disk_size_gb])
                row_data.extend(disk_used_gb_daily)
                row_data.extend(disk_used_pct_daily)
                row_data.extend(disk_free_gb_daily)
                row_data.extend(disk_free_pct_daily)
                
                ws.append(row_data)
                apply_ec2_row_formatting(ws, ws.max_row, fixed_cols, daily_metric_groups, disk_fixed_cols, disk_daily_groups, windows, disk_size_gb)
    
    auto_size(ws)


def apply_ec2_row_formatting(ws, row, fixed_cols, daily_metric_groups, disk_fixed_cols, disk_daily_groups, windows, disk_size_gb):
    """Apply borders and threshold coloring to an EC2 row."""
    days = len(windows)
    col = 1
    
    for _ in fixed_cols:
        ws.cell(row=row, column=col).border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold_type in daily_metric_groups:
        for _ in windows:
            cell = ws.cell(row=row, column=col)
            cell.border = THIN_BORDER
            if cell.value is not None and isinstance(cell.value, (int, float)):
                cell.value = round(cell.value, 2)
                cell.alignment = CENTER
                if colorize and threshold_type == "percent":
                    apply_threshold_color(cell, cell.value, "percent")
            col += 1
    
    for _ in disk_fixed_cols:
        cell = ws.cell(row=row, column=col)
        cell.border = THIN_BORDER
        cell.alignment = CENTER
        col += 1
    
    for label, key, fill, colorize, threshold_type in disk_daily_groups:
        for _ in windows:
            cell = ws.cell(row=row, column=col)
            cell.border = THIN_BORDER
            if cell.value is not None and isinstance(cell.value, (int, float)):
                cell.value = round(cell.value, 2)
                cell.alignment = CENTER
                if colorize:
                    if threshold_type == "percent":
                        apply_threshold_color(cell, cell.value, "percent")
                    elif threshold_type == "storage_percent" and disk_size_gb:
                        apply_threshold_color(cell, cell.value, "storage_percent", disk_size_gb)
            col += 1


# -----------------------------------------------------
# RDS Sheet Builder
# -----------------------------------------------------

def build_rds_sheet(wb: Workbook, windows: List[tuple]) -> None:
    """Build the RDS metrics sheet."""
    fixed_cols = ["DB Identifier", "Endpoint", "Allocated Storage(GB)"]
    metric_groups = [
        ("CPU_Average(%)", "cpu_avg", CPU_FILL, True, "percent"),
        ("CPU_Minimum(%)", "cpu_min", CPU_FILL, True, "percent"),
        ("CPU_Maximum(%)", "cpu_max", CPU_FILL, True, "percent"),
        ("FreeMem_Average(GB)", "free_avg", MEM_FILL, False, None),
        ("FreeMem_Minimum(GB)", "free_min", MEM_FILL, False, None),
        ("FreeMem_Maximum(GB)", "free_max", MEM_FILL, False, None),
        ("Storage_Used(GB)", "storage_used", STORAGE_FILL, True, "storage_percent"),
        ("Storage_Free(GB)", "storage_free", STORAGE_FILL, False, None),
    ]
    
    ws = wb.create_sheet("RDS")
    days = len(windows)
    
    # Header row 1
    col = 1
    for h in fixed_cols:
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.fill = TOP_LEFT_FILL
        cell.border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold in metric_groups:
        start_col = col
        end_col = col + days - 1
        ws.merge_cells(start_row=1, start_column=start_col, end_row=1, end_column=end_col)
        cell = ws.cell(row=1, column=start_col, value=label)
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.fill = fill
        cell.border = THIN_BORDER
        for c in range(start_col, end_col + 1):
            ws.cell(row=1, column=c).border = THIN_BORDER
        col = end_col + 1
    
    # Header row 2
    col = 1
    for _ in fixed_cols:
        cell = ws.cell(row=2, column=col, value="")
        cell.border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold in metric_groups:
        for (st, en, dlabel) in windows:
            cell = ws.cell(row=2, column=col, value=dlabel)
            cell.font = HEADER_FONT
            cell.alignment = CENTER
            cell.border = THIN_BORDER
            col += 1
    
    ws.freeze_panes = ws.cell(row=3, column=len(fixed_cols) + 1)
    
    instances = []
    paginator = CLIENTS["rds"].get_paginator("describe_db_instances")
    for page in paginator.paginate():
        instances.extend(page.get("DBInstances", []))
    
    print(f"Found {len(instances)} RDS instances")
    
    for idx, inst in enumerate(instances):
        if (idx + 1) % 5 == 0:
            print(f"Processing RDS instance {idx + 1}/{len(instances)}")
        
        identifier = inst["DBInstanceIdentifier"]
        endpoint = inst.get("Endpoint", {}).get("Address", "N/A")
        allocated_storage_gb = inst.get("AllocatedStorage", 0)
        
        row_data = [identifier, endpoint, allocated_storage_gb]
        
        per_day = {
            "cpu_avg": [], "cpu_min": [], "cpu_max": [],
            "free_avg": [], "free_min": [], "free_max": [],
            "storage_used": [], "storage_free": [],
        }
        
        dims = [{"Name": "DBInstanceIdentifier", "Value": identifier}]
        
        for (st, en, _lbl) in windows:
            cpu = get_metric_for_window("AWS/RDS", "CPUUtilization", dims, st, en, unit="Percent")
            if cpu:
                per_day["cpu_avg"].append(cpu.get("Average"))
                per_day["cpu_min"].append(cpu.get("Minimum"))
                per_day["cpu_max"].append(cpu.get("Maximum"))
            else:
                per_day["cpu_avg"].append(None)
                per_day["cpu_min"].append(None)
                per_day["cpu_max"].append(None)
            
            free = get_metric_for_window("AWS/RDS", "FreeableMemory", dims, st, en, unit="Bytes")
            if free:
                to_gb = lambda v: v / (1024 ** 3) if v else None
                per_day["free_avg"].append(to_gb(free.get("Average")))
                per_day["free_min"].append(to_gb(free.get("Minimum")))
                per_day["free_max"].append(to_gb(free.get("Maximum")))
            else:
                per_day["free_avg"].append(None)
                per_day["free_min"].append(None)
                per_day["free_max"].append(None)
            
            free_storage_bytes = get_metric_average_only("AWS/RDS", "FreeStorageSpace", dims, st, en)
            
            if free_storage_bytes is not None and allocated_storage_gb:
                free_storage_gb = free_storage_bytes / (1024 ** 3)
                used_storage_gb = allocated_storage_gb - free_storage_gb
                per_day["storage_used"].append(max(0, used_storage_gb))
                per_day["storage_free"].append(max(0, free_storage_gb))
            else:
                per_day["storage_used"].append(None)
                per_day["storage_free"].append(None)
        
        for key in ["cpu_avg", "cpu_min", "cpu_max", "free_avg", "free_min", "free_max", "storage_used", "storage_free"]:
            row_data.extend(per_day[key])
        
        ws.append(row_data)
        
        # Apply formatting
        row = ws.max_row
        col = 1
        for _ in fixed_cols:
            ws.cell(row=row, column=col).border = THIN_BORDER
            col += 1
        
        for label, key, fill, colorize, threshold_type in metric_groups:
            for _ in windows:
                cell = ws.cell(row=row, column=col)
                cell.border = THIN_BORDER
                if cell.value is not None and isinstance(cell.value, (int, float)):
                    cell.value = round(cell.value, 2)
                    cell.alignment = CENTER
                    if colorize:
                        if threshold_type == "percent":
                            apply_threshold_color(cell, cell.value, "percent")
                        elif threshold_type == "storage_percent" and allocated_storage_gb:
                            apply_threshold_color(cell, cell.value, "storage_percent", allocated_storage_gb)
                col += 1
    
    auto_size(ws)


# -----------------------------------------------------
# ECS Sheet Builder
# -----------------------------------------------------

def build_ecs_sheet(wb: Workbook, windows: List[tuple]) -> None:
    """Build the ECS metrics sheet."""
    fixed_cols = ["Service Name"]
    metric_groups = [
        ("CPU_Maximum(%)", "cpu_max", CPU_FILL, True, "percent"),
        ("Memory Utilization(%)", "mem_avg", MEM_FILL, True, "percent"),
        ("Min Allocated Tasks", "min_desired", CPU_FILL, False, None),
        ("Max Allocated Tasks", "max_desired", CPU_FILL, False, None),
        ("Max Running Tasks", "max_running", CPU_FILL, False, None),
    ]
    
    ws = wb.create_sheet("ECS")
    days = len(windows)
    
    # Header row 1
    col = 1
    for h in fixed_cols:
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.fill = TOP_LEFT_FILL
        cell.border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold in metric_groups:
        start_col = col
        end_col = col + days - 1
        ws.merge_cells(start_row=1, start_column=start_col, end_row=1, end_column=end_col)
        cell = ws.cell(row=1, column=start_col, value=label)
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.fill = fill
        cell.border = THIN_BORDER
        for c in range(start_col, end_col + 1):
            ws.cell(row=1, column=c).border = THIN_BORDER
        col = end_col + 1
    
    # Header row 2
    col = 1
    for _ in fixed_cols:
        cell = ws.cell(row=2, column=col, value="")
        cell.border = THIN_BORDER
        col += 1
    
    for label, key, fill, colorize, threshold in metric_groups:
        for (st, en, dlabel) in windows:
            cell = ws.cell(row=2, column=col, value=dlabel)
            cell.font = HEADER_FONT
            cell.alignment = CENTER
            cell.border = THIN_BORDER
            col += 1
    
    ws.freeze_panes = ws.cell(row=3, column=len(fixed_cols) + 1)
    
    services = []
    cluster_paginator = CLIENTS["ecs"].get_paginator("list_clusters")
    for cp in cluster_paginator.paginate():
        for cluster_arn in cp.get("clusterArns", []):
            cluster_name = cluster_arn.split("/")[-1]
            svc_paginator = CLIENTS["ecs"].get_paginator("list_services")
            for sp in svc_paginator.paginate(cluster=cluster_arn):
                arns = sp.get("serviceArns", [])
                for chunk in [arns[i:i + 10] for i in range(0, len(arns), 10)]:
                    if not chunk:
                        continue
                    desc = CLIENTS["ecs"].describe_services(cluster=cluster_arn, services=chunk)
                    for svc in desc.get("services", []):
                        services.append({
                            "clusterArn": cluster_arn,
                            "clusterName": cluster_name,
                            "serviceName": svc["serviceName"],
                        })
    
    print(f"Found {len(services)} ECS services")
    
    for svc in services:
        cluster_arn = svc["clusterArn"]
        cluster_name = svc["clusterName"]
        service_name = svc["serviceName"]
        
        row_data = [service_name]
        per_day = {"cpu_max": [], "mem_avg": [], "min_desired": [], "max_desired": [], "max_running": []}
        
        dims = [
            {"Name": "ClusterName", "Value": cluster_name},
            {"Name": "ServiceName", "Value": service_name},
        ]
        
        for (st, en, _lbl) in windows:
            cpu = get_metric_for_window("AWS/ECS", "CPUUtilization", dims, st, en, unit="Percent")
            mem = get_metric_for_window("AWS/ECS", "MemoryUtilization", dims, st, en, unit="Percent")
            per_day["cpu_max"].append(cpu.get("Maximum") if cpu else None)
            per_day["mem_avg"].append(mem.get("Average") if mem else None)
        
        min_tasks, max_tasks = None, None
        try:
            scaling = CLIENTS["autoscaling"].describe_scalable_targets(
                ServiceNamespace="ecs",
                ResourceIds=[f"service/{cluster_name}/{service_name}"],
                ScalableDimension="ecs:service:DesiredCount",
            )
            if scaling.get("ScalableTargets"):
                target = scaling["ScalableTargets"][0]
                min_tasks = target.get("MinCapacity")
                max_tasks = target.get("MaxCapacity")
        except Exception:
            pass
        
        running = None
        try:
            desc = CLIENTS["ecs"].describe_services(cluster=cluster_arn, services=[service_name])
            if desc.get("services"):
                running = desc["services"][0].get("runningCount")
        except Exception:
            pass
        
        per_day["min_desired"] = [min_tasks] * days
        per_day["max_desired"] = [max_tasks] * days
        per_day["max_running"] = [running] * days
        
        for key in ["cpu_max", "mem_avg", "min_desired", "max_desired", "max_running"]:
            row_data.extend(per_day[key])
        
        ws.append(row_data)
        
        # Apply formatting
        row = ws.max_row
        col = 1
        for _ in fixed_cols:
            ws.cell(row=row, column=col).border = THIN_BORDER
            col += 1
        
        for label, key, fill, colorize, threshold_type in metric_groups:
            for _ in windows:
                cell = ws.cell(row=row, column=col)
                cell.border = THIN_BORDER
                if cell.value is not None and isinstance(cell.value, (int, float)):
                    cell.value = round(cell.value, 2)
                    cell.alignment = CENTER
                    if colorize and threshold_type == "percent":
                        apply_threshold_color(cell, cell.value, "percent")
                col += 1
    
    auto_size(ws)


# -----------------------------------------------------
# Notification Handlers
# -----------------------------------------------------

def get_smtp_secret() -> tuple:
    """Get SMTP credentials from Secrets Manager."""
    secret_key = CONFIG["notifications"]["email"].get("secrets_manager_key", "utilization-report-smtp")
    resp = CLIENTS["secretsmanager"].get_secret_value(SecretId=secret_key)
    secret = json.loads(resp["SecretString"])
    return secret["smtp_username"], secret["smtp_password"]


def upload_to_s3(buf: io.BytesIO, slug: str) -> tuple:
    """Upload report to S3."""
    bucket = CONFIG["aws"]["s3_bucket"]
    prefix = CONFIG["aws"].get("s3_prefix", "utilization-reports/")
    key = f"{prefix}{CONFIG['report']['name'].replace(' ', '-')}-{slug}.xlsx"
    
    CLIENTS["s3"].put_object(
        Body=buf.getvalue(),
        Bucket=bucket,
        Key=key,
        ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    return bucket, key


def send_email_notification(bucket: str, key: str, date_range_str: str, slug: str) -> None:
    """Send email notification with report attachment."""
    email_config = CONFIG["notifications"]["email"]
    
    if not email_config.get("enabled", False):
        print("Email notifications disabled")
        return
    
    smtp_username, smtp_password = get_smtp_secret()
    response = CLIENTS["s3"].get_object(Bucket=bucket, Key=key)
    attachment = response["Body"].read()
    
    recipients = email_config.get("recipients", [])
    sender = email_config.get("sender", "noreply@example.com")
    report_name = CONFIG["report"]["name"]
    
    subject = f"{report_name} ({date_range_str})"
    
    body = f"""
    <html>
    <body style="font-family: Arial, Helvetica, sans-serif; color: #1f2937; line-height: 1.6;">
        <p><strong>Hi Team,</strong></p>
        <p>Please find the attached <strong>{report_name}</strong>,
        covering the services <strong>EC2, RDS, and ECS</strong> along with the running inventory.</p>
        <p>This report covers the period from <strong>{date_range_str}</strong>.</p>
        <p style="font-style: italic; color: #6b7280;">Note: This is a system-generated email sent via automation.</p>
        <p><strong>Regards,</strong><br/><strong>Infrastructure Team</strong></p>
    </body>
    </html>
    """
    
    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "html"))
    
    filename = f"{report_name.replace(' ', '-')}-{slug}.xlsx"
    part = MIMEApplication(attachment, Name=filename)
    part["Content-Disposition"] = f'attachment; filename="{filename}"'
    msg.attach(part)
    
    smtp_host = email_config.get("smtp_host", "email-smtp.us-east-1.amazonaws.com")
    smtp_port = email_config.get("smtp_port", 587)
    
    server = smtplib.SMTP(smtp_host, smtp_port)
    server.starttls()
    server.login(smtp_username, smtp_password)
    server.sendmail(sender, recipients, msg.as_string())
    server.quit()
    
    print(f"Email sent to {len(recipients)} recipients")


def send_sns_notification(bucket: str, key: str, date_range_str: str) -> None:
    """Send SNS notification."""
    sns_config = CONFIG["notifications"]["sns"]
    
    if not sns_config.get("enabled", False):
        print("SNS notifications disabled")
        return
    
    topic_arn = sns_config.get("topic_arn")
    if not topic_arn:
        print("SNS topic ARN not configured")
        return
    
    report_name = CONFIG["report"]["name"]
    
    message = {
        "report_name": report_name,
        "date_range": date_range_str,
        "s3_bucket": bucket,
        "s3_key": key,
        "s3_url": f"s3://{bucket}/{key}",
        "timestamp": datetime.now(pytz.utc).isoformat()
    }
    
    CLIENTS["sns"].publish(
        TopicArn=topic_arn,
        Subject=f"{report_name} Generated",
        Message=json.dumps(message, indent=2),
        MessageAttributes={
            "report_type": {
                "DataType": "String",
                "StringValue": "utilization"
            }
        }
    )
    
    print(f"SNS notification sent to {topic_arn}")


# -----------------------------------------------------
# Lambda Handler
# -----------------------------------------------------

def handler(event: dict, context) -> dict:
    """Lambda function handler."""
    print("=" * 60)
    print(f"Starting {CONFIG['report']['name']} generation...")
    print(f"Frequency: {CONFIG['report']['frequency']}")
    print(f"Thresholds: Warning={CONFIG['thresholds']['warning']}%, Critical={CONFIG['thresholds']['critical']}%")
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
        print(f"EC2 done. Elapsed: {(datetime.now() - start_time).seconds}s")
    
    if services.get("rds", True):
        print("\n[2/3] Building RDS sheet...")
        build_rds_sheet(wb, windows)
        print(f"RDS done. Elapsed: {(datetime.now() - start_time).seconds}s")
    
    if services.get("ecs", True):
        print("\n[3/3] Building ECS sheet...")
        build_ecs_sheet(wb, windows)
        print(f"ECS done. Elapsed: {(datetime.now() - start_time).seconds}s")
    
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    
    print("\nUploading to S3...")
    bucket, key = upload_to_s3(buf, slug)
    
    print("Sending notifications...")
    send_email_notification(bucket, key, date_range_str, slug)
    send_sns_notification(bucket, key, date_range_str)
    
    total_time = (datetime.now() - start_time).seconds
    print(f"\n{'=' * 60}")
    print(f"COMPLETE! Total time: {total_time}s")
    print(f"Report: s3://{bucket}/{key}")
    print(f"{'=' * 60}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "message": f"Report generated in {total_time}s",
            "s3_bucket": bucket,
            "s3_key": key,
            "date_range": date_range_str
        })
    }


# Allow direct execution for testing
if __name__ == "__main__":
    handler({}, None)
