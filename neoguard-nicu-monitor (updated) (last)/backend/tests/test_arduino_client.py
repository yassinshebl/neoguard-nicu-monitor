"""
Tests for the Arduino Vibration Client (Simulation Mode)
========================================================
"""

import pytest
from backend.actuators.arduino_vibration_client import ArduinoVibrationClient
from backend.neoguard_config import NeoGuardConfig


@pytest.fixture
def sim_client():
    """Client in simulation mode (serial disabled)."""
    config = NeoGuardConfig()
    config.ARDUINO_SERIAL_ENABLED = False
    config.SIMULATION_MODE = True
    return ArduinoVibrationClient(config)


class TestArduinoClientSimulation:
    """Test that the Arduino client works correctly in simulation mode."""

    def test_ping(self, sim_client):
        result = sim_client.ping()
        assert "SIM:OK:PING" == result

    def test_svs_start(self, sim_client):
        result = sim_client.svs_start()
        assert "SIM:OK:SVS_START" == result

    def test_svs_stop(self, sim_client):
        result = sim_client.svs_stop()
        assert "SIM:OK:SVS_STOP" == result

    def test_rescue_start(self, sim_client):
        result = sim_client.rescue_start()
        assert "SIM:OK:RESCUE_START" == result

    def test_rescue_stop(self, sim_client):
        result = sim_client.rescue_stop()
        assert "SIM:OK:RESCUE_STOP" == result

    def test_stop_all(self, sim_client):
        result = sim_client.stop_all()
        assert "SIM:OK:STOP_ALL" == result

    def test_get_status(self, sim_client):
        result = sim_client.get_status()
        assert "SIM:OK:STATUS" == result

    def test_not_connected_in_sim(self, sim_client):
        assert sim_client.is_connected is False

    def test_shutdown_safe(self, sim_client):
        """Shutdown should not crash even when not connected."""
        sim_client.shutdown()
        assert sim_client.is_connected is False

    def test_send_cmd_arbitrary(self, sim_client):
        result = sim_client.send_cmd("CUSTOM_CMD")
        assert result == "SIM:OK:CUSTOM_CMD"
