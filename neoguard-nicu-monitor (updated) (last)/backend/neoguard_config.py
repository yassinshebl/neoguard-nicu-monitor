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
from backend.threshold_profiles import resolve_profile_name, get_profile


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


def _env_str(key: str, default: str) -> str:
    """Read a string from an environment variable."""
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip()


@dataclass
class NeoGuardConfig:
    """
    Centralised configuration for the NeoGuard NICU system.

    Every field can be overridden by setting an environment variable
    with the same name (e.g. SIMULATION_MODE=false).
    """

    # ------------------------------------------------------------------
    # Deployment Role & Control Loop
    # ------------------------------------------------------------------
    # Determines which machine this backend is running on.
    # "server"       → API/dashboard only, NO hardware access (default, safe)
    # "raspberry_pi" → Full hardware control (sensors, GPIO, SVS audio, actuators)
    DEPLOYMENT_ROLE: str = field(
        default_factory=lambda: _env_str("DEPLOYMENT_ROLE", "server")
    )
    # Master switch for the background hardware control loop.
    # Must be True AND DEPLOYMENT_ROLE="raspberry_pi" to start the loop.
    # Defaults to False for safety — the server never runs the loop.
    ENABLE_CONTROL_LOOP: bool = field(
        default_factory=lambda: _env_bool("ENABLE_CONTROL_LOOP", False)
    )

    # ------------------------------------------------------------------
    # Threshold Profile (see backend/threshold_profiles.py)
    # ------------------------------------------------------------------
    # "bench_23yo_servo"  → DEFAULT. Lab bench testing: 23-year-old adult PPG
    #                       + servo-actuated breathing simulator. NOT for
    #                       clinical diagnosis.
    # "clinical_neonatal" → Real/final neonatal graduation-project profile.
    #                       NOT clinically validated; for use only under
    #                       qualified medical supervision.
    # Missing -> defaults to bench_23yo_servo silently. Invalid value ->
    # falls back to bench_23yo_servo AND logs a warning (see
    # threshold_profiles.resolve_profile_name).
    THRESHOLD_PROFILE: str = field(
        default_factory=lambda: resolve_profile_name(os.getenv("THRESHOLD_PROFILE"))
    )
    # True  -> bench/lab adult+servo test mode (matches bench_23yo_servo).
    # False -> real neonatal mode (matches clinical_neonatal).
    # This is a separate switch from THRESHOLD_PROFILE so callers can check
    # "are we in scenario-testing mode" without string-comparing profile names.
    ENABLE_SCENARIO_TESTING: bool = field(
        default_factory=lambda: _env_bool("ENABLE_SCENARIO_TESTING", True)
    )

    # ------------------------------------------------------------------
    # Committee Demo Mode (additive, opt-in, safe)
    # ------------------------------------------------------------------
    # Optional presentation mode that lets the dashboard seed a complete raw
    # demo telemetry timeline into InfluxDB so the normal Pi system loop runs
    # the REAL apnea/sepsis models on it — without shortening model windows or
    # needing SSH access. Demo seed/reset endpoints are gated: they only work
    # when ENABLE_SCENARIO_TESTING=true OR DEMO_MODE_ENABLED=true, and return
    # HTTP 403 otherwise. This never affects normal live-sensor operation.
    DEMO_MODE_ENABLED: bool = field(
        default_factory=lambda: _env_bool("DEMO_MODE_ENABLED", False)
    )
    # Tag value written on every seeded demo point (Influx tag "source"). Live
    # sensor data never carries this tag, which is exactly how demo and live
    # readings are kept isolated during ML prediction and latest-vitals reads.
    DEMO_SOURCE_TAG: str = field(
        default_factory=lambda: _env_str("DEMO_SOURCE_TAG", "committee_demo")
    )
    # How long (seconds) an activated demo context stays active before it
    # auto-expires and the system returns to live mode. Reset clears it sooner.
    # Default 900s (15 min) so a sepsis demo (300s prediction interval) fires
    # comfortably before the context expires.
    DEMO_CONTEXT_TTL_SEC: int = field(
        default_factory=lambda: _env_int("DEMO_CONTEXT_TTL_SEC", 900)
    )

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
    # SVS Audio Prevention (MAX98357A I2S Amplifiers + LRA Actuators)
    # ------------------------------------------------------------------
    # Master switch for audio-based SVS prevention via MAX98357A boards.
    # Set to True on the Raspberry Pi; must remain False on the server.
    SVS_AUDIO_ENABLED: bool = field(
        default_factory=lambda: _env_bool("SVS_AUDIO_ENABLED", False)
    )
    # sounddevice output device index for the MAX98357A I2S interface.
    SVS_AUDIO_DEVICE_ID: int = field(
        default_factory=lambda: _env_int("SVS_AUDIO_DEVICE_ID", 1)
    )
    # Stochastic frequency range for LRA excitation (Hz).
    SVS_FREQ_MIN: float = field(
        default_factory=lambda: _env_float("SVS_FREQ_MIN", 140.0)
    )
    SVS_FREQ_MAX: float = field(
        default_factory=lambda: _env_float("SVS_FREQ_MAX", 170.0)
    )
    # Stochastic amplitude range (0.0 – 1.0 fraction of full scale).
    SVS_AMP_MIN: float = field(
        default_factory=lambda: _env_float("SVS_AMP_MIN", 0.08)
    )
    SVS_AMP_MAX: float = field(
        default_factory=lambda: _env_float("SVS_AMP_MAX", 0.16)
    )

    # ------------------------------------------------------------------
    # Termination Actuator (MAX98357A + VLV101040A LRA) — confirmed apnea
    # ------------------------------------------------------------------
    # Termination is NOT SVS. SVS (above) is the preventive stochastic
    # vibration used on medium/high apnea risk predictions. Termination is
    # the reactive, fixed-frequency burst fired when apnea is CONFIRMED
    # (rule-based detection), independent of SVS.
    # Master switch — must be True on the Pi, always False on the server.
    TERMINATION_ENABLED: bool = field(
        default_factory=lambda: _env_bool("TERMINATION_ENABLED", False)
    )
    # ALSA device string for the termination amplifier output.
    TERMINATION_ALSA_DEVICE: str = field(
        default_factory=lambda: _env_str("TERMINATION_ALSA_DEVICE", "plughw:2,0")
    )
    # Fixed termination burst frequency (Hz).
    TERMINATION_FREQUENCY_HZ: float = field(
        default_factory=lambda: _env_float("TERMINATION_FREQUENCY_HZ", 250.0)
    )
    # Termination burst duration (seconds).
    TERMINATION_DURATION_SEC: float = field(
        default_factory=lambda: _env_float("TERMINATION_DURATION_SEC", 4.0)
    )
    # Termination amplitude (0.0–1.0). Hard safety cap enforced in
    # pi_services/termination/termination_actuator_controller.py: must be
    # > 0 and <= 0.20, regardless of what this is set to.
    TERMINATION_AMPLITUDE: float = field(
        default_factory=lambda: _env_float("TERMINATION_AMPLITUDE", 0.18)
    )
    # Audio sample rate for the generated termination WAV burst.
    TERMINATION_SAMPLE_RATE: int = field(
        default_factory=lambda: _env_int("TERMINATION_SAMPLE_RATE", 48000)
    )
    # Ramp up/down duration (ms) to avoid DC clicks / sharp transients.
    TERMINATION_RAMP_MS: float = field(
        default_factory=lambda: _env_float("TERMINATION_RAMP_MS", 100.0)
    )

    # ------------------------------------------------------------------
    # Apnea Prevention System (SVS — Smart Vibratory Stimulation)
    # ------------------------------------------------------------------
    # Master switch — set to False to disable prevention entirely.
    PREVENTION_ENABLED: bool = field(
        default_factory=lambda: _env_bool("PREVENTION_ENABLED", True)
    )

    # Total duration of a single SVS prevention session (seconds).
    # Prototype default: 10 minutes = 600 s.
    PREVENTION_SESSION_DURATION_SEC: int = field(
        default_factory=lambda: _env_int("PREVENTION_SESSION_DURATION_SEC", 600)
    )
    # Alias for readability in SVS-specific code.
    SVS_SESSION_DURATION_SEC: int = field(
        default_factory=lambda: _env_int("SVS_SESSION_DURATION_SEC", 600)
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
    # Alias for readability.
    SVS_COOLDOWN_SEC: int = field(
        default_factory=lambda: _env_int("SVS_COOLDOWN_SEC", 300)
    )

    # ------------------------------------------------------------------
    # Rescue Vibration (triggered by confirmed apnea detection)
    # ------------------------------------------------------------------
    # Duration of the rescue vibration burst (seconds).
    # After this, breathing is rechecked.
    RESCUE_VIBRATION_DURATION_SEC: int = field(
        default_factory=lambda: _env_int("RESCUE_VIBRATION_DURATION_SEC", 20)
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

    # Seconds to wait after vibrator OFF before trusting the camera respiration
    # signal, because mattress vibration can cause marker motion artifacts.
    RESPIRATION_SETTLING_DELAY_SEC: int = field(
        default_factory=lambda: _env_int("RESPIRATION_SETTLING_DELAY_SEC", 2)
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
    # Humidity Monitoring (Status Thresholds)
    # ------------------------------------------------------------------
    HUMIDITY_LOW_THRESHOLD: float = field(
        default_factory=lambda: _env_float("HUMIDITY_LOW_THRESHOLD", 40.0)
    )
    HUMIDITY_HIGH_THRESHOLD: float = field(
        default_factory=lambda: _env_float("HUMIDITY_HIGH_THRESHOLD", 70.0)
    )

    # ------------------------------------------------------------------
    # Humidity Actuator Control (Humidifier Relay)
    # ------------------------------------------------------------------
    # Humidifier turns ON when humidity drops below this %.
    HUMIDIFIER_ON_BELOW_PCT: float = field(
        default_factory=lambda: _env_float("HUMIDIFIER_ON_BELOW_PCT", 40.0)
    )
    # Humidifier turns OFF when humidity rises above this %.
    HUMIDIFIER_OFF_ABOVE_PCT: float = field(
        default_factory=lambda: _env_float("HUMIDIFIER_OFF_ABOVE_PCT", 60.0)
    )
    # High humidity warning threshold for dashboard alert.
    HUMIDITY_HIGH_WARNING_PCT: float = field(
        default_factory=lambda: _env_float("HUMIDITY_HIGH_WARNING_PCT", 70.0)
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
    #
    # NOTE: Vibration (prevention + rescue) is controlled via I2S audio
    # (AudioSVSController -> MAX98357A -> LRA actuators), NOT GPIO.
    GPIO_PIN_HEATER: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_HEATER", 12)
    )
    GPIO_PIN_FAN: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_FAN", 17)
    )
    GPIO_PIN_HUMIDIFIER: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_HUMIDIFIER", 27)
    )
    GPIO_PIN_BUZZER: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_BUZZER", 26)
    )
    GPIO_PIN_SVS_ENABLE: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_SVS_ENABLE", 22)
    )
    GPIO_PIN_TERMINATION_ENABLE: int = field(
        default_factory=lambda: _env_int("GPIO_PIN_TERMINATION_ENABLE", 25)
    )

    # ------------------------------------------------------------------
    # Prediction Scheduling Intervals
    # ------------------------------------------------------------------
    # How often the system loop runs apnea prediction (seconds).
    APNEA_PREDICTION_INTERVAL_SEC: int = field(
        default_factory=lambda: _env_int("APNEA_PREDICTION_INTERVAL_SEC", 60)
    )
    # How often the system loop runs sepsis prediction (seconds).
    SEPSIS_PREDICTION_INTERVAL_SEC: int = field(
        default_factory=lambda: _env_int("SEPSIS_PREDICTION_INTERVAL_SEC", 300)
    )

    # ------------------------------------------------------------------
    # Data Freshness / Debug Endpoints
    # ------------------------------------------------------------------
    # Latest vitals older than this are considered stale and are NOT treated
    # as live data (query_latest_sensor_values returns data_status="stale"
    # and nulls out heart_rate/spo2/respiration_rate/skin_temp).
    VITALS_FRESHNESS_WINDOW_SEC: int = field(
        default_factory=lambda: _env_int("VITALS_FRESHNESS_WINDOW_SEC", 600)
    )
    # Master switch for dev-only diagnostic endpoints (e.g. predictions/debug).
    # The debug endpoint is enabled when EITHER this OR ENABLE_SCENARIO_TESTING
    # is true (so bench/lab testing gets diagnostics for free, default False
    # here to avoid redundant duplicate switches).
    ENABLE_DEBUG_ENDPOINTS: bool = field(
        default_factory=lambda: _env_bool("ENABLE_DEBUG_ENDPOINTS", False)
    )

    def __post_init__(self) -> None:
        """
        Apply the active threshold profile to thermal/humidity fields that
        were NOT explicitly overridden via environment variable. Explicit
        env vars always win over the profile — this only fills in fields
        the user didn't set, so there is one central place (ThresholdProfile)
        defining "what counts as abnormal" per profile instead of duplicating
        numbers across files.
        """
        profile = get_profile(self.THRESHOLD_PROFILE)
        profile_overrides = {
            "TARGET_AIR_TEMP_C": profile.target_air_temp_c,
            "HEATER_ON_BELOW_C": profile.heater_on_below_c,
            "HEATER_OFF_ABOVE_C": profile.heater_off_above_c,
            "HIGH_TEMP_WARNING_C": profile.high_temp_warning_c,
            "CRITICAL_HIGH_TEMP_C": profile.critical_high_temp_c,
            "LOW_TEMP_WARNING_C": profile.low_temp_warning_c,
            "HUMIDITY_LOW_THRESHOLD": profile.humidity_low_threshold,
            "HUMIDITY_HIGH_THRESHOLD": profile.humidity_high_threshold,
        }
        for env_name, profile_value in profile_overrides.items():
            if os.getenv(env_name) is None:
                setattr(self, env_name, profile_value)

    # ------------------------------------------------------------------
    # Convenience properties
    # ------------------------------------------------------------------
    @property
    def vibration_cycle_sec(self) -> int:
        """Total seconds for one ON+OFF vibration cycle."""
        return self.VIBRATION_ON_SEC + self.VIBRATION_OFF_SEC

    @property
    def active_profile(self):
        """Return the resolved ThresholdProfile for the current THRESHOLD_PROFILE."""
        return get_profile(self.THRESHOLD_PROFILE)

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

        if self.HUMIDIFIER_ON_BELOW_PCT >= self.HUMIDIFIER_OFF_ABOVE_PCT:
            warnings.append(
                f"HUMIDIFIER_ON_BELOW_PCT ({self.HUMIDIFIER_ON_BELOW_PCT}) "
                f"must be < HUMIDIFIER_OFF_ABOVE_PCT ({self.HUMIDIFIER_OFF_ABOVE_PCT}) for hysteresis."
            )

        if self.VIBRATION_ON_SEC <= 0 or self.VIBRATION_OFF_SEC <= 0:
            warnings.append("VIBRATION_ON_SEC and VIBRATION_OFF_SEC must be > 0.")

        if self.PREVENTION_SESSION_DURATION_SEC <= 0:
            warnings.append("PREVENTION_SESSION_DURATION_SEC must be > 0.")

        if self.RESCUE_VIBRATION_DURATION_SEC <= 0:
            warnings.append("RESCUE_VIBRATION_DURATION_SEC must be > 0.")

        if self.TERMINATION_DURATION_SEC <= 0:
            warnings.append("TERMINATION_DURATION_SEC must be > 0.")

        if self.TERMINATION_FREQUENCY_HZ <= 0:
            warnings.append("TERMINATION_FREQUENCY_HZ must be > 0.")

        if not (0 < self.TERMINATION_AMPLITUDE <= 0.20):
            warnings.append(
                f"TERMINATION_AMPLITUDE ({self.TERMINATION_AMPLITUDE}) must be > 0 "
                f"and <= 0.20 (hard safety cap)."
            )

        if self.VITALS_FRESHNESS_WINDOW_SEC <= 0:
            warnings.append("VITALS_FRESHNESS_WINDOW_SEC must be > 0.")

        return warnings


# ------------------------------------------------------------------
# Module-level singleton — import this everywhere
# ------------------------------------------------------------------
cfg = NeoGuardConfig()
