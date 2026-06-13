"""
Tests for NeoGuard InfluxDB Event Logger
========================================
"""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
import pytest
from backend.db.event_logger import log_system_event, query_system_events


def test_log_system_event_success():
    """Verify that a system event is successfully formatted and written."""
    with patch("backend.db.influx_client.get_influx_client") as mock_get:
        mock_client = MagicMock()
        mock_write_api = MagicMock()
        mock_client.write_api.return_value = mock_write_api
        mock_get.return_value = mock_client

        success = log_system_event(
            patient_id="baby_99",
            event_type="HEATER_ON",
            severity="Normal",
            message="Heater turned ON because air temp fell below 36.2 C",
            details={"temperature_c": 36.1},
        )

        assert success is True
        mock_client.write_api.assert_called_once()
        mock_write_api.write.assert_called_once()
        mock_client.close.assert_called_once()

        # Check that details are present in the written Point
        args, kwargs = mock_write_api.write.call_args
        point = kwargs["record"]
        assert point._name == "system_events"
        assert point._tags["patient_id"] == "baby_99"
        assert point._tags["event_type"] == "HEATER_ON"
        assert point._tags["severity"] == "Normal"
        assert point._fields["message"] == "Heater turned ON because air temp fell below 36.2 C"
        assert "36.1" in point._fields["details_json"]


def test_log_system_event_failure():
    """Verify that event logging fails gracefully when InfluxDB raises an error."""
    with patch("backend.db.influx_client.get_influx_client") as mock_get:
        mock_client = MagicMock()
        mock_write_api = MagicMock()
        mock_write_api.write.side_effect = Exception("Write failed")
        mock_client.write_api.return_value = mock_write_api
        mock_get.return_value = mock_client

        success = log_system_event(
            patient_id="baby_99",
            event_type="VIBRATION_ON",
            severity="High",
            message="Mattress vibration started",
        )

        assert success is False


def test_query_system_events():
    """Verify that event query formats InfluxDB table records into dictionaries."""
    with patch("backend.db.influx_client.get_influx_client") as mock_get:
        mock_client = MagicMock()
        mock_query_api = MagicMock()
        mock_client.query_api.return_value = mock_query_api
        mock_get.return_value = mock_client

        # Mock InfluxDB query response records
        mock_record = MagicMock()
        mock_record.values = {
            "_time": datetime(2026, 6, 13, 12, 0, 0, tzinfo=timezone.utc),
            "patient_id": "baby_99",
            "event_type": "TEMP_WARNING_HIGH",
            "severity": "Warning",
            "message": "Incubator temperature high",
            "details_json": '{"temperature_c": 37.6}',
        }
        mock_table = MagicMock()
        mock_table.records = [mock_record]
        mock_query_api.query.return_value = [mock_table]

        events = query_system_events("baby_99", limit=10)

        assert len(events) == 1
        event = events[0]
        assert event["patient_id"] == "baby_99"
        assert event["event_type"] == "TEMP_WARNING_HIGH"
        assert event["severity"] == "Warning"
        assert event["message"] == "Incubator temperature high"
        assert event["details"] == {"temperature_c": 37.6}
        assert "2026-06-13" in event["timestamp"]

        mock_query_api.query.assert_called_once()
        mock_client.close.assert_called_once()
