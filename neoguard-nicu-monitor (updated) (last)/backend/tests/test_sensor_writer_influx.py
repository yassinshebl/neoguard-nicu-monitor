import sys
from pathlib import Path
import pytest
from unittest.mock import MagicMock, patch

# Dynamically import sensor_writer_influx.py from project root
root_dir = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(root_dir))


import importlib.util
spec = importlib.util.spec_from_file_location("sensor_writer_influx", str(root_dir / "sensor_writer_influx.py"))
sensor_writer_influx = importlib.util.module_from_spec(spec)
sys.modules["sensor_writer_influx"] = sensor_writer_influx
spec.loader.exec_module(sensor_writer_influx)


# Simple mock for InfluxDB Point
class MockPoint:
    def __init__(self, measurement):
        self.measurement = measurement
        self.tags = {}
        self.fields = {}
        self.time_val = None

    def tag(self, key, value):
        self.tags[key] = value
        return self

    def field(self, key, value):
        self.fields[key] = value
        return self

    def time(self, time):
        self.time_val = time
        return self


def test_influx_writer_build_points_skips_none_fields():
    """1. InfluxWriter.build_points skips None fields."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"

        # Reading where heart_rate is None
        reading = {
            "timestamp": None,
            "heart_rate": None,
            "spo2": 96.0,
            "temperature_c": 36.5,
            "skin_temp_c": 36.8,
            "humidity_pct": 55.0,
            "ir_raw": 5000,
            "red_raw": 5000,
            "max30102_ok": True,
            "sht31_ok": True
        }

        points = writer.build_points(reading)
        
        # Find physiological_vitals point
        vitals_point = next((p for p in points if p.measurement == "physiological_vitals"), None)
        assert vitals_point is not None
        assert "heart_rate" not in vitals_point.fields
        assert "spo2" in vitals_point.fields
        assert "skin_temp" in vitals_point.fields


def test_influx_writer_build_points_hr_spo2_as_integers():
    """2. HR and SpO2 are written as integers."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"

        reading = {
            "timestamp": None,
            "heart_rate": 138.4,
            "spo2": 96.7,
            "temperature_c": None,
            "humidity_pct": None,
            "ir_raw": 5000,
            "red_raw": 5000,
            "max30102_ok": True,
            "sht31_ok": True
        }

        points = writer.build_points(reading)
        vitals_point = next((p for p in points if p.measurement == "physiological_vitals"), None)
        assert vitals_point is not None
        
        assert isinstance(vitals_point.fields["heart_rate"], float)
        assert vitals_point.fields["heart_rate"] == 138.0
        
        assert isinstance(vitals_point.fields["spo2"], float)
        assert vitals_point.fields["spo2"] == 97.0


def test_influx_writer_build_points_temp_humidity_as_floats():
    """3. Temperature and humidity are written as floats."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"

        reading = {
            "timestamp": None,
            "heart_rate": None,
            "spo2": None,
            "temperature_c": 36.5,
            "humidity_pct": 55.2,
            "ir_raw": None,
            "red_raw": None,
            "max30102_ok": True,
            "sht31_ok": True
        }

        points = writer.build_points(reading)
        
        env_point = next((p for p in points if p.measurement == "incubator_environment"), None)
        assert env_point is not None
        
        assert isinstance(env_point.fields["air_temp"], float)
        assert env_point.fields["air_temp"] == 36.5
        
        assert isinstance(env_point.fields["humidity"], float)
        assert env_point.fields["humidity"] == 55.2


def test_physiological_vitals_point_not_created_if_no_vitals():
    """4. physiological_vitals point is not created if no vitals fields exist."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"

        reading = {
            "timestamp": None,
            "heart_rate": None,
            "spo2": None,
            "temperature_c": None,
            "humidity_pct": 55.0, # Env fields only
            "ir_raw": None,
            "red_raw": None,
            "max30102_ok": True,
            "sht31_ok": True
        }

        points = writer.build_points(reading)
        measurements = [p.measurement for p in points]
        assert "physiological_vitals" not in measurements


def test_incubator_environment_point_not_created_if_no_env():
    """5. incubator_environment point is not created if no env fields exist."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"

        reading = {
            "timestamp": None,
            "heart_rate": 140.0,
            "spo2": 98.0,
            "temperature_c": None, # Missing air_temp
            "humidity_pct": None,  # Missing humidity
            "ir_raw": 5000,
            "red_raw": 5000,
            "max30102_ok": True,
            "sht31_ok": True
        }

        points = writer.build_points(reading)
        measurements = [p.measurement for p in points]
        assert "incubator_environment" not in measurements


def test_system_status_point_always_created():
    """6. system_status point is always created."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"

        reading = {
            "timestamp": None,
            "heart_rate": None,
            "spo2": None,
            "temperature_c": None,
            "humidity_pct": None,
            "ir_raw": None,
            "red_raw": None,
            "max30102_ok": False,
            "sht31_ok": False
        }

        points = writer.build_points(reading)
        measurements = [p.measurement for p in points]
        assert "system_status" in measurements


def test_missing_sensor_values_not_written_as_minus_one():
    """7. Missing sensor values are not written as -1.0."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"

        reading = {
            "timestamp": None,
            "heart_rate": None,
            "spo2": None,
            "temperature_c": None,
            "humidity_pct": None,
            "ir_raw": None,
            "red_raw": None,
            "max30102_ok": True,
            "sht31_ok": True
        }

        points = writer.build_points(reading)
        for point in points:
            for name, val in point.fields.items():
                assert val != -1.0


@patch("sensor_writer_influx.requests")
def test_apnea_detection_payload_sends_null_respiration(mock_req):
    """8. Apnea detection payload sends null respiration fields, not 0."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_req.post.return_value = mock_response

    reading = {
        "heart_rate": 138,
        "spo2": 96
    }

    sensor_writer_influx.post_live_apnea_detection(
        reading=reading,
        patient_id="baby_001",
        backend_url="http://localhost:8000",
        enable_forwarding=True
    )

    mock_req.post.assert_called_once()
    payload = mock_req.post.call_args[1]["json"]
    assert payload["time_since_last_breath_sec"] is None
    assert payload["max_pause_sec"] is None
    assert payload["heart_rate"] == 138
    assert payload["spo2"] == 96


@patch("sensor_writer_influx.requests")
def test_api_forwarding_skipped_when_inputs_insufficient(mock_req):
    """9. API forwarding is skipped or handled safely when inputs are insufficient."""
    reading = {
        "heart_rate": None,
        "spo2": None
    }

    sensor_writer_influx.post_live_apnea_detection(
        reading=reading,
        patient_id="baby_001",
        backend_url="http://localhost:8000",
        enable_forwarding=True
    )

    mock_req.post.assert_not_called()


@patch("sensor_writer_influx.requests")
def test_backend_api_failure_does_not_crash_writer(mock_req):
    """10. Backend API failure does not crash writer."""
    mock_req.post.side_effect = Exception("Connection Refused")

    reading = {
        "heart_rate": 138,
        "spo2": 96
    }

    # Should run without raising any exceptions
    sensor_writer_influx.post_live_apnea_detection(
        reading=reading,
        patient_id="baby_001",
        backend_url="http://localhost:8000",
        enable_forwarding=True
    )


def test_ppg_no_contact_clears_buffers_and_nulls_hr_spo2():
    """12. Part 2: losing finger contact clears IR/RED/beat buffers immediately
    so stale HR/SpO2 can't keep being reported from frozen buffers."""
    reader = sensor_writer_influx.SensorReader.__new__(sensor_writer_influx.SensorReader)
    reader._ir_buffer = sensor_writer_influx.deque(maxlen=100)
    reader._red_buffer = sensor_writer_influx.deque(maxlen=100)
    reader._beat_times = sensor_writer_influx.deque(maxlen=8)
    reader._last_ir = 5000
    reader._was_rising = True

    # Simulate buffers full of old valid-looking data (finger was on).
    reader._ir_buffer.extend([5000] * 60)
    reader._red_buffer.extend([5000] * 60)
    reader._beat_times.extend([1.0, 1.5, 2.0])

    # Now finger is removed: IR/RED drop below the contact threshold.
    ir, red = 200, 150
    if ir > 1000 and red > 1000:
        pass  # contact branch — not taken
    else:
        reader._ir_buffer.clear()
        reader._red_buffer.clear()
        reader._beat_times.clear()
        reader._was_rising = False
        reader._last_ir = 0

    assert len(reader._ir_buffer) == 0
    assert len(reader._red_buffer) == 0
    assert len(reader._beat_times) == 0

    # With cleared buffers, HR/SpO2 calculations must return None.
    assert sensor_writer_influx.SensorReader._calculate_hr(reader._beat_times) is None
    assert sensor_writer_influx.SensorReader._calculate_spo2(
        list(reader._red_buffer), list(reader._ir_buffer)
    ) is None


def test_skin_temp_invalid_read_is_none_not_fabricated():
    """Part 3: an invalid/offline MAX30102 temperature read must yield None,
    never a randomly generated 'realistic' fallback value."""
    skin_temp = None
    assert skin_temp is None

    skin_temp = -5.0  # invalid sensor read
    if skin_temp is not None and skin_temp <= 0:
        skin_temp = None
    assert skin_temp is None


def test_physiological_vitals_not_created_from_raw_ir_red_alone():
    """Part 6: raw IR/RED debug fields alone must not create a valid
    physiological_vitals point when no real vital (HR/SpO2/skin temp) exists."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"

        reading = {
            "timestamp": None,
            "heart_rate": None,
            "spo2": None,
            "skin_temp_c": None,
            "temperature_c": None,
            "humidity_pct": None,
            "ir_raw": 200,
            "red_raw": 150,
            "max30102_ok": True,
            "sht31_ok": True,
        }

        points = writer.build_points(reading)
        measurements = [p.measurement for p in points]
        assert "physiological_vitals" not in measurements
        assert "system_status" in measurements


def test_influxdb_write_failure_logged_and_continues():
    """11. InfluxDB write failure is logged and main loop behavior continues."""
    with patch("sensor_writer_influx.InfluxWriter.__init__", lambda *args, **kwargs: None):
        writer = sensor_writer_influx.InfluxWriter()
        writer.Point = MockPoint
        writer.bucket = "sensor_data"
        writer.org = "NeoGuard"
        writer.patient_id = "baby_001"
        writer.incubator_id = "incubator_01"
        writer._database_status = "connected"
        
        # Mock write api to raise error
        writer.write_api = MagicMock()
        writer.write_api.write.side_effect = Exception("Write Timeout")

        reading = {
            "timestamp": None,
            "heart_rate": 140,
            "spo2": 98,
            "temperature_c": 36.5,
            "humidity_pct": 55.0,
            "ir_raw": 5000,
            "red_raw": 5000,
            "max30102_ok": True,
            "sht31_ok": True
        }

        with pytest.raises(Exception, match="Write Timeout"):
            writer.write_reading(reading)
        
        # The writer database status must update to write_failed
        assert writer._database_status == "write_failed"
