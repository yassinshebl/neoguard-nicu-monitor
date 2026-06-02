"""
NeoGuard NICU Monitoring System — Central Configuration
========================================================

All configurable thresholds, timing parameters, GPIO pin assignments,
and operating modes are defined in this single module.

IMPORTANT — PROTOTYPE DEFAULTS ONLY
------------------------------------
The values below are engineering defaults for development and testing.
They are NOT clinically validated and must NOT be used in actual
patient care without review and approval by qualified medical staff.

Configuration Hierarchy:
  1. Environment variables (highest priority)
  2. Values in this file (defaults)

Usage:
  from backend.neoguard_config import cfg
  print(cfg.SIMULATION_MODE)
"""

import os
from dataclasses import dataclass, field


def _env_bool(key: str, default: bool) -> bool:
    """Read a boolean from an environment variable."""
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_float(key: str, default: float) -> float:
    """Read a float from an environment variable."""
    val = os.getenv(key)
    if val is None:
        return default
    try:
        return float(val)
    except ValueError:
        return default


def _env_int(key: str, default: int) -> int:
    """Read an integer from an environment variable."""
    val = os.getenv(key)
    if val is None:
        return default
    try:
        return int(val)
    except ValueError:
        return default


@dataclass
class NeoGuardConfig:
    """
    Centralised configuration for the NeoGuard NICU system.

    Every field can be overridden by setting an environment variable
    with the same name (e.g. SIMULATION_MODE=false).
    """

    # ------------------------------------------------------------------
    # Operating Mode
    # ------------------------------------------------------------------
    # When True, actuator commands are logged but no real GPIO is used.
    # Always ship with SIMULATION_MODE=True to prevent accidental
    # hardware activation during development.
    SIMULATION_MODE: bool = field(
        default_factory=lambda: _env_bool("SIMULATION_MODE", True)
    )
    # When True *and* SIMULATION_MODE is False, GPIO pins are accessed.
    # Requires RPi.GPIO on the Raspberry Pi.
    GPIO_ENABLED: bool = field(
        default_factory=lambda: _env_bool("GPIO_ENABLED", False)
    )

    # ------------------------------------------------------------------
    # Apnea Prevention System
    # ------------------------------------------------------------------
    # Master switch — set to False to disable prevention entirely.
    PREVENTION_ENABLED: bool = field(
        default_factory=lambda: _env_bool("PREVENTION_ENABLED", True)
    )

    # Total duration of a single prevention session (seconds).
    # Prototype default: 10 minutes = 600 s.
    PREVENTION_SESSION_DURATION_SEC: int = field(
        default_factory=lambda: _env_int("PREVENTION_SESSION_DURATION_SEC", 600)
    )

    # Vibration motor ON time within a session cycle (seconds).
    VIBRATION_ON_SEC: int = field(
        default_factory=lambda: _env_int("VIBRATION_ON_SEC", 10)
    )

    # Vibration motor OFF (rest) time within a session cycle (seconds).
    VIBRATION_OFF_SEC: int = field(
        default_factory=lambda: _env_int("VIBRATION_OFF_SEC", 20)
    )

    # Cooldown period after a completed prevention session (seconds).
    # During cooldown, new elevated predictions do NOT restart a session.
    PREVENTION_COOLDOWN_SEC: int = field(
        default_factory=lambda: _env_int("PREVENTION_COOLDOWN_SEC", 300)
    )

    # ------------------------------------------------------------------
    # Apnea Risk Thresholds (applied to ML probability output)
    # ------------------------------------------------------------------
    # Probability >= this value triggers MEDIUM risk.
    APNEA_MEDIUM_RISK_THRESHOLD: float = field(
        default_factory=lambda: _env_float("APNEA_MEDIUM_RISK_THRESHOLD", 0.30)
    )
    # Probability >= this value triggers HIGH risk.
    APNEA_HIGH_RISK_THRESHOLD: float = field(
        default_factory=lambda: _env_float("APNEA_HIGH_RISK_THRESHOLD", 0.70)
    )

    # ------------------------------------------------------------------
    # Confirmed Apnea Detection (Real-Time Breathing Monitor)
    # ------------------------------------------------------------------
    # Continuous breathing absence (seconds) before confirming apnea.
    CONFIRMED_APNEA_ABSENCE_SEC: int = field(
        default_factory=lambda: _env_int("CONFIRMED_APNEA_ABSENCE_SEC", 20)
    )

    # Seconds to wait after vibrator OFF before trusting radar data,
    # because mattress vibration affects radar readings.
    RADAR_SETTLING_DELAY_SEC: int = field(
        default_factory=lambda: _env_int("RADAR_SETTLING_DELAY_SEC", 2)
    )

    # ------------------------------------------------------------------
    # Thermal Control (Heater + Fan)
    # ------------------------------------------------------------------
    # Target air temperature inside the incubator (°C).
    TARGET_AIR_TEMP_C: float = field(
        default_factory=lambda: _env_float("TARGET_AIR_TEMP_C", 36.5)
    )

    # Heater turns ON when temperature drops below this (°C).
    HEATER_ON_BELOW_C: float = field(
        default_factory=lambda: _env_float("HEATER_ON_BELOW_C", 36.2)
    )

    # Heater turns OFF when temperature rises above this (°C).
    # Must be > HEATER_ON_BELOW_C to create hysteresis deadband.
    HEATER_OFF_ABOVE_C: float = field(
        default_factory=lambda: _env_float("HEATER_OFF_ABOVE_C", 36.7)
    )

    # Dashboard warning threshold (°C).
    HIGH_TEMP_WARNING_C: float = field(
        default_factory=lambda: _env_float("HIGH_TEMP_WARNING_C", 37.5)
    )

    # Emergency shutdown threshold (°C).
    # NOTE: Software-only thermal protection is NOT sufficient for safety.
    # An independent physical thermal cutoff, fuse, and thermostat
    # should ALWAYS be installed outside of software control.
    CRITICAL_HIGH_TEMP_C: float = field(
        default_factory=lambda: _env_float("CRITICAL_HIGH_TEMP_C", 38.0)
    )

    # Low temperature warning threshold (°C).
    LOW_TEMP_WARNING_C: float = field(
        default_factory=lambda: _env_float("LOW_TEMP_WARNING_C", 35.5)
    )

    # Fan continues running for this many seconds after heater shutdown,
    # to dissipate residual heat from the heating element.
    FAN_POST_HEATER_RUN_SEC: int = field(
        default_factory=lambda: _env_int("FAN_POST_HEATER_RUN_SEC", 30)
    )

    # ------------------------------------------------------------------
    # Humidity Monitoring (monitoring only — no actuator)
    # ------------------------------------------------------------------
    HUMIDITY_LOW_THRESHOLD: float = field(
        default_factory=lambda: _env_float("HUMIDITY_LOW_THRESHOLD", 40.0)
    )
    HUMIDITY_HIGH_THRESHOLD: float = field(
        default_factory=lambda: _env_float("HUMIDITY_HIGH_THRESHOLD", 70.0)
    )

    # ------------------------------------------------------------------
    # Sepsis Advisory Thresholds
    # ------------------------------------------------------------------
    # Applied to the sepsis model's physiological_deterioration_percentage.
    SEPSIS_MEDIUM_THRESHOLD_PCT: float = field(
        default_factory=lambda: _env_float("SEPSIS_MEDIUM_THRESHOLD_PCT", 30.0)
    )
    SEPSIS_HIGH_THRESHOLD_PCT: float = field(
        default_factory=lambda: _env_float("SEPSIS_HIGH_THRESHOLD_PCT", 60.0)
    )

    # ------------------------------------------------------------------
    # GPIO Pin Assignments (BCM numbering, Raspberry Pi)
    # ------------------------------------------------------------------
    # Only used when GPIO_ENABLED=True and SIMULATION_MODE=False.
    # Change these to match your physical wiring.
    GPIO_PIN_VIBRATOR: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_VIBRATOR", 17)
    )
    GPIO_PIN_HEATER: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_HEATER", 27)
    )
    GPIO_PIN_FAN: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_FAN", 22)
    )
    GPIO_PIN_BUZZER: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_BUZZER", 23)
    )

    # ------------------------------------------------------------------
    # Convenience properties
    # ------------------------------------------------------------------
    @property
    def vibration_cycle_sec(self) -> int:
        """Total seconds for one ON+OFF vibration cycle."""
        return self.VIBRATION_ON_SEC + self.VIBRATION_OFF_SEC

    def validate(self) -> list[str]:
        """
        Check for configuration inconsistencies.
        Returns a list of warning messages (empty = all OK).
        """
        warnings: list[str] = []

        if self.HEATER_ON_BELOW_C >= self.HEATER_OFF_ABOVE_C:
            warnings.append(
                f"HEATER_ON_BELOW_C ({self.HEATER_ON_BELOW_C}) must be < "
                f"HEATER_OFF_ABOVE_C ({self.HEATER_OFF_ABOVE_C}) for hysteresis."
            )

        if self.HEATER_OFF_ABOVE_C >= self.HIGH_TEMP_WARNING_C:
            warnings.append(
                f"HEATER_OFF_ABOVE_C ({self.HEATER_OFF_ABOVE_C}) should be < "
                f"HIGH_TEMP_WARNING_C ({self.HIGH_TEMP_WARNING_C})."
            )

        if self.HIGH_TEMP_WARNING_C >= self.CRITICAL_HIGH_TEMP_C:
            warnings.append(
                f"HIGH_TEMP_WARNING_C ({self.HIGH_TEMP_WARNING_C}) should be < "
                f"CRITICAL_HIGH_TEMP_C ({self.CRITICAL_HIGH_TEMP_C})."
            )

        if self.APNEA_MEDIUM_RISK_THRESHOLD >= self.APNEA_HIGH_RISK_THRESHOLD:
            warnings.append(
                f"APNEA_MEDIUM_RISK_THRESHOLD ({self.APNEA_MEDIUM_RISK_THRESHOLD}) "
                f"must be < APNEA_HIGH_RISK_THRESHOLD ({self.APNEA_HIGH_RISK_THRESHOLD})."
            )

        if self.HUMIDITY_LOW_THRESHOLD >= self.HUMIDITY_HIGH_THRESHOLD:
            warnings.append(
                f"HUMIDITY_LOW_THRESHOLD ({self.HUMIDITY_LOW_THRESHOLD}) "
                f"must be < HUMIDITY_HIGH_THRESHOLD ({self.HUMIDITY_HIGH_THRESHOLD})."
            )

        if self.VIBRATION_ON_SEC <= 0 or self.VIBRATION_OFF_SEC <= 0:
            warnings.append("VIBRATION_ON_SEC and VIBRATION_OFF_SEC must be > 0.")

        if self.PREVENTION_SESSION_DURATION_SEC <= 0:
            warnings.append("PREVENTION_SESSION_DURATION_SEC must be > 0.")

        return warnings


# ------------------------------------------------------------------
# Module-level singleton — import this everywhere
# ------------------------------------------------------------------
cfg = NeoGuardConfig()
