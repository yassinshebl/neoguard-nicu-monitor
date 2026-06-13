"""
Tests for NeoGuard Humidity Monitor
==================================
"""

import pytest
from backend.neoguard_config import NeoGuardConfig
from backend.control.humidity_monitor import HumidityMonitor


def test_humidity_normal():
    cfg = NeoGuardConfig()
    cfg.HUMIDITY_LOW_THRESHOLD = 40.0
    cfg.HUMIDITY_HIGH_THRESHOLD = 70.0
    monitor = HumidityMonitor(cfg)

    status = monitor.process_humidity(55.0)
    assert status["humidity_pct"] == 55.0
    assert status["humidity_status"] == "Normal"
    assert status["alarm_active"] is False
    assert "stable" in status["recommended_action"]


def test_humidity_warning_low():
    cfg = NeoGuardConfig()
    cfg.HUMIDITY_LOW_THRESHOLD = 40.0
    monitor = HumidityMonitor(cfg)

    status = monitor.process_humidity(35.0)
    assert status["humidity_pct"] == 35.0
    assert status["humidity_status"] == "Warning Low"
    assert status["alarm_active"] is True
    assert "Low incubator humidity" in status["recommended_action"]


def test_humidity_warning_high():
    cfg = NeoGuardConfig()
    cfg.HUMIDITY_HIGH_THRESHOLD = 70.0
    monitor = HumidityMonitor(cfg)

    status = monitor.process_humidity(75.0)
    assert status["humidity_pct"] == 75.0
    assert status["humidity_status"] == "Warning High"
    assert status["alarm_active"] is True
    assert "Elevated incubator humidity" in status["recommended_action"]


def test_humidity_missing():
    cfg = NeoGuardConfig()
    monitor = HumidityMonitor(cfg)

    status = monitor.process_humidity(None)
    assert status["humidity_pct"] is None
    assert status["humidity_status"] == "Normal"
    assert status["alarm_active"] is False


def test_humidity_custom_thresholds():
    cfg = NeoGuardConfig()
    cfg.HUMIDITY_LOW_THRESHOLD = 45.0
    cfg.HUMIDITY_HIGH_THRESHOLD = 65.0
    monitor = HumidityMonitor(cfg)

    # 42.0 is low under custom thresholds (since 42 < 45)
    status_low = monitor.process_humidity(42.0)
    assert status_low["humidity_status"] == "Warning Low"

    # 68.0 is high under custom thresholds (since 68 > 65)
    status_high = monitor.process_humidity(68.0)
    assert status_high["humidity_status"] == "Warning High"
