"""
Tests for NeoGuard Sepsis Advisory Logic
========================================
"""

import math
import pytest
from backend.neoguard_config import NeoGuardConfig
from backend.control.sepsis_advisory import SepsisAdvisoryManager


def test_sepsis_low_risk():
    cfg = NeoGuardConfig()
    manager = SepsisAdvisoryManager(cfg)

    status = manager.get_advisory(score_percentage=15.0, main_contributors=["Fever/Hyperthermia detected (38.8°C)"])

    assert status["risk_level"] == "Low"
    assert status["severity"] == "Normal"
    assert status["percentage"] == 15.0
    assert "Routine nursing care" in status["clinical_recommendation"]
    assert "Fever/Hyperthermia detected (38.8°C)" in status["main_contributors"]
    assert status["caregiver_action_required"] is False
    assert status["requires_immediate_attention"] is False


def test_sepsis_moderate_risk():
    cfg = NeoGuardConfig()
    manager = SepsisAdvisoryManager(cfg)

    status = manager.get_advisory(score_percentage=45.0, main_contributors=["Bradycardia (Reduced HR, min=95 bpm)"])

    assert status["risk_level"] == "Moderate"
    assert status["severity"] == "Warning"
    assert status["percentage"] == 45.0
    assert "Increase frequency of clinical observations" in status["clinical_recommendation"]
    assert status["caregiver_action_required"] is False
    assert status["requires_immediate_attention"] is False


def test_sepsis_high_risk():
    cfg = NeoGuardConfig()
    manager = SepsisAdvisoryManager(cfg)

    status = manager.get_advisory(score_percentage=70.0, main_contributors=["Severe SpO2 Instability (Critical desaturation down to 75%)"])

    assert status["risk_level"] == "High"
    assert status["severity"] == "High"
    assert status["percentage"] == 70.0
    assert "Urgent clinical review requested" in status["clinical_recommendation"]
    assert status["caregiver_action_required"] is True
    assert status["requires_immediate_attention"] is False


def test_sepsis_critical_risk():
    cfg = NeoGuardConfig()
    manager = SepsisAdvisoryManager(cfg)

    status = manager.get_advisory(score_percentage=85.0, main_contributors=["Hypothermia detected (35.2°C)"])

    assert status["risk_level"] == "Critical"
    assert status["severity"] == "Critical"
    assert status["percentage"] == 85.0
    assert "CRITICAL ALERT: High risk of shock" in status["clinical_recommendation"]
    assert status["caregiver_action_required"] is True
    assert status["requires_immediate_attention"] is True


def test_sepsis_missing_or_invalid_data():
    cfg = NeoGuardConfig()
    manager = SepsisAdvisoryManager(cfg)

    # 1. Test None
    status_none = manager.get_advisory(score_percentage=None)
    assert status_none["risk_level"] == "Unknown"
    assert status_none["percentage"] is None
    assert status_none["severity"] == "Normal"
    assert "unavailable" in status_none["clinical_recommendation"]
    assert status_none["caregiver_action_required"] is False

    # 2. Test NaN
    status_nan = manager.get_advisory(score_percentage=float("nan"))
    assert status_nan["risk_level"] == "Unknown"
    assert status_nan["percentage"] is None

    # 3. Test negative
    status_neg = manager.get_advisory(score_percentage=-10.0)
    assert status_neg["risk_level"] == "Unknown"


def test_sepsis_custom_config_thresholds():
    cfg = NeoGuardConfig()
    # Override defaults
    cfg.SEPSIS_MEDIUM_THRESHOLD_PCT = 20.0
    cfg.SEPSIS_HIGH_THRESHOLD_PCT = 50.0

    manager = SepsisAdvisoryManager(cfg)

    # 25% should be Moderate (since 20 <= 25 < 50)
    status_mod = manager.get_advisory(score_percentage=25.0)
    assert status_mod["risk_level"] == "Moderate"

    # 55% should be High (since 50 <= 55 < 80)
    status_high = manager.get_advisory(score_percentage=55.0)
    assert status_high["risk_level"] == "High"
