"""
Unit tests for AWS Utilization Report
=====================================
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch, MagicMock
import pytz


class TestConfiguration:
    """Tests for configuration loading."""
    
    def test_default_config_values(self):
        """Test that default configuration values are set correctly."""
        # Import after potential environment setup
        import sys
        sys.path.insert(0, 'src')
        
        with patch.dict('os.environ', {}, clear=True):
            with patch('builtins.open', side_effect=FileNotFoundError):
                from src.lambda_function import load_config
                config = load_config()
        
        assert config['report']['frequency'] == 'weekly'
        assert config['thresholds']['warning'] == 50
        assert config['thresholds']['critical'] == 70
        assert config['report']['services']['ec2'] == True
        assert config['report']['services']['rds'] == True
        assert config['report']['services']['ecs'] == True

    def test_env_var_override(self):
        """Test that environment variables override config values."""
        with patch.dict('os.environ', {
            'THRESHOLD_WARNING': '60',
            'THRESHOLD_CRITICAL': '80',
            'REPORT_FREQUENCY': 'daily'
        }):
            with patch('builtins.open', side_effect=FileNotFoundError):
                from src.lambda_function import load_config
                config = load_config()
        
        assert config['thresholds']['warning'] == 60
        assert config['thresholds']['critical'] == 80
        assert config['report']['frequency'] == 'daily'


class TestDateWindows:
    """Tests for date window calculation."""
    
    def test_weekly_windows_returns_7_days(self):
        """Test that weekly frequency returns 7 date windows."""
        from src.lambda_function import get_date_windows
        
        windows = get_date_windows('weekly')
        
        assert len(windows) == 7
        for start, end, label in windows:
            assert isinstance(start, datetime)
            assert isinstance(end, datetime)
            assert isinstance(label, str)
    
    def test_daily_windows_returns_1_day(self):
        """Test that daily frequency returns 1 date window."""
        from src.lambda_function import get_date_windows
        
        windows = get_date_windows('daily')
        
        assert len(windows) == 1
    
    def test_monthly_windows_returns_30_days(self):
        """Test that monthly frequency returns 30 date windows."""
        from src.lambda_function import get_date_windows
        
        windows = get_date_windows('monthly')
        
        assert len(windows) == 30
    
    def test_windows_are_in_utc(self):
        """Test that date windows are in UTC timezone."""
        from src.lambda_function import get_date_windows
        
        windows = get_date_windows('weekly')
        
        for start, end, label in windows:
            assert start.tzinfo == pytz.utc
            assert end.tzinfo == pytz.utc


class TestMetricHelpers:
    """Tests for CloudWatch metric helper functions."""
    
    @patch('src.lambda_function.CLIENTS')
    def test_get_metric_returns_none_for_empty_datapoints(self, mock_clients):
        """Test that empty datapoints return None."""
        mock_clients['cloudwatch'].get_metric_statistics.return_value = {
            'Datapoints': []
        }
        
        from src.lambda_function import get_metric_for_window
        
        result = get_metric_for_window(
            'AWS/EC2',
            'CPUUtilization',
            [{'Name': 'InstanceId', 'Value': 'i-test'}],
            datetime.now(pytz.utc) - timedelta(days=1),
            datetime.now(pytz.utc)
        )
        
        assert result is None
    
    @patch('src.lambda_function.CLIENTS')
    def test_get_metric_returns_statistics(self, mock_clients):
        """Test that metric statistics are returned correctly."""
        mock_clients['cloudwatch'].get_metric_statistics.return_value = {
            'Datapoints': [
                {
                    'Timestamp': datetime.now(pytz.utc),
                    'Average': 45.5,
                    'Minimum': 10.0,
                    'Maximum': 85.0
                }
            ]
        }
        
        from src.lambda_function import get_metric_for_window
        
        result = get_metric_for_window(
            'AWS/EC2',
            'CPUUtilization',
            [{'Name': 'InstanceId', 'Value': 'i-test'}],
            datetime.now(pytz.utc) - timedelta(days=1),
            datetime.now(pytz.utc)
        )
        
        assert result['Average'] == 45.5
        assert result['Minimum'] == 10.0
        assert result['Maximum'] == 85.0


class TestEBSVolumeLookup:
    """Tests for EBS volume lookup functionality."""
    
    @patch('src.lambda_function.CLIENTS')
    def test_empty_instance_list_returns_empty_map(self, mock_clients):
        """Test that empty instance list returns empty volume map."""
        from src.lambda_function import get_ebs_volumes_for_instances
        
        result = get_ebs_volumes_for_instances([])
        
        assert result == {}
        mock_clients['ec2'].get_paginator.assert_not_called()
    
    @patch('src.lambda_function.CLIENTS')
    def test_volumes_mapped_to_instances(self, mock_clients):
        """Test that volumes are correctly mapped to instances."""
        mock_paginator = MagicMock()
        mock_paginator.paginate.return_value = [
            {
                'Volumes': [
                    {
                        'VolumeId': 'vol-test123',
                        'Size': 100,
                        'Attachments': [
                            {
                                'InstanceId': 'i-test123',
                                'Device': '/dev/sda1'
                            }
                        ]
                    }
                ]
            }
        ]
        mock_clients['ec2'].get_paginator.return_value = mock_paginator
        
        from src.lambda_function import get_ebs_volumes_for_instances
        
        result = get_ebs_volumes_for_instances(['i-test123'])
        
        assert 'i-test123' in result
        assert len(result['i-test123']) == 1
        assert result['i-test123'][0]['volume_id'] == 'vol-test123'
        assert result['i-test123'][0]['size_gb'] == 100


class TestDiskMatching:
    """Tests for EBS to CloudWatch disk matching."""
    
    def test_match_returns_none_for_empty_cw_disks(self):
        """Test that empty CloudWatch disks returns None."""
        from src.lambda_function import match_ebs_to_cloudwatch
        
        result = match_ebs_to_cloudwatch('/dev/sda1', [])
        
        assert result is None
    
    def test_match_linux_root_device(self):
        """Test matching Linux root device to CloudWatch disk."""
        from src.lambda_function import match_ebs_to_cloudwatch
        
        cw_disks = [
            {
                'path': '/',
                'device': 'xvda1',
                'fstype': 'ext4',
                'dimensions': [],
                'is_windows': False
            }
        ]
        
        result = match_ebs_to_cloudwatch('/dev/sda1', cw_disks, is_windows=False)
        
        assert result is not None
        assert result['path'] == '/'
    
    def test_match_windows_c_drive(self):
        """Test matching Windows C: drive."""
        from src.lambda_function import match_ebs_to_cloudwatch
        
        cw_disks = [
            {
                'path': 'C:',
                'device': 'C:',
                'fstype': 'LogicalDisk',
                'dimensions': [],
                'is_windows': True
            }
        ]
        
        result = match_ebs_to_cloudwatch('/dev/sda1', cw_disks, is_windows=True)
        
        assert result is not None
        assert result['path'] == 'C:'


class TestThresholdColoring:
    """Tests for threshold coloring logic."""
    
    def test_critical_threshold(self):
        """Test that values at critical threshold are colored red."""
        from src.lambda_function import apply_threshold_color, RED_FILL, CONFIG
        
        mock_cell = MagicMock()
        CONFIG['thresholds']['critical'] = 70
        
        apply_threshold_color(mock_cell, 75.0, 'percent')
        
        assert mock_cell.fill == RED_FILL
    
    def test_warning_threshold(self):
        """Test that values at warning threshold are colored orange."""
        from src.lambda_function import apply_threshold_color, ORANGE_FILL, CONFIG
        
        mock_cell = MagicMock()
        CONFIG['thresholds']['warning'] = 50
        CONFIG['thresholds']['critical'] = 70
        
        apply_threshold_color(mock_cell, 55.0, 'percent')
        
        assert mock_cell.fill == ORANGE_FILL
    
    def test_below_warning_no_fill(self):
        """Test that values below warning threshold have no fill change."""
        from src.lambda_function import apply_threshold_color, CONFIG
        
        mock_cell = MagicMock()
        original_fill = mock_cell.fill
        CONFIG['thresholds']['warning'] = 50
        
        apply_threshold_color(mock_cell, 30.0, 'percent')
        
        # Fill should not be changed
        assert mock_cell.fill == original_fill


class TestDiskMetrics:
    """Tests for disk metrics calculation."""
    
    def test_disk_metrics_returns_empty_for_none_cw_disk(self):
        """Test that None cw_disk returns empty metrics."""
        from src.lambda_function import get_disk_used_free
        
        result = get_disk_used_free(
            None,
            100,
            datetime.now(pytz.utc) - timedelta(days=1),
            datetime.now(pytz.utc)
        )
        
        assert result['used_gb'] is None
        assert result['free_gb'] is None
        assert result['used_pct'] is None
        assert result['free_pct'] is None
    
    @patch('src.lambda_function.get_metric_average_only')
    def test_linux_disk_metrics_calculation(self, mock_get_metric):
        """Test Linux disk metrics calculation."""
        mock_get_metric.side_effect = [
            50 * (1024 ** 3),  # used_bytes = 50 GB
            50 * (1024 ** 3),  # free_bytes = 50 GB
            50.0               # used_percent
        ]
        
        from src.lambda_function import get_disk_used_free
        
        cw_disk = {
            'path': '/',
            'device': 'xvda1',
            'dimensions': [],
            'is_windows': False
        }
        
        result = get_disk_used_free(
            cw_disk,
            100,
            datetime.now(pytz.utc) - timedelta(days=1),
            datetime.now(pytz.utc)
        )
        
        assert result['used_gb'] == pytest.approx(50.0, rel=0.1)
        assert result['free_gb'] == pytest.approx(50.0, rel=0.1)


class TestExcelGeneration:
    """Tests for Excel report generation."""
    
    def test_auto_size_function(self):
        """Test that auto_size function works without errors."""
        from openpyxl import Workbook
        from src.lambda_function import auto_size
        
        wb = Workbook()
        ws = wb.active
        ws['A1'] = 'Test Header'
        ws['A2'] = 'Test Value'
        
        # Should not raise any exception
        auto_size(ws)
        
        # Column width should be set
        assert ws.column_dimensions['A'].width is not None


# Integration test (requires AWS credentials)
@pytest.mark.integration
class TestIntegration:
    """Integration tests that require AWS credentials."""
    
    @pytest.mark.skip(reason="Requires AWS credentials")
    def test_full_report_generation(self):
        """Test full report generation (requires AWS)."""
        from src.lambda_function import handler
        
        result = handler({}, None)
        
        assert result['statusCode'] == 200


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
