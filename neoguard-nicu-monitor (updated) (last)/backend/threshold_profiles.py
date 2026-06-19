"""
NeoGuard Threshold Profiles — Central Threshold Resolver
==========================================================

Defines exactly two threshold profiles and resolves which one is active
(via THRESHOLD_PROFILE in backend/neoguard_config.py). Every module that
needs an HR / SpO2 / apnea-pause / thermal / humidity threshold should read
it from the active ThresholdProfile (cfg.active_profile) instead of
hardcoding numbers — this is the single source of truth.

Profiles
--------
bench_23yo_servo (DEFAULT):
    Lab bench testing: a 23-year-old adult's PPG signal + a servo-actuated
    mechanical breathing simulator. Adult resting HR/SpO2 are very different
    from neonatal norms — using clinical_neonatal thresholds against an
    adult signal causes constant false "bradycardia"/"desaturation" alarms
    (e.g. a healthy adult resting HR of 55-65 bpm is NOT bradycardia, but it
    IS below the neonatal bradycardia threshold of 100 bpm).
    NOT FOR CLINICAL DIAGNOSIS — bench/lab testing only.

clinical_neonatal:
    The real thresholds for the final NICU graduation deployment. NOT
    clinically validated — for use only under qualified medical supervision.
    This profile is never deleted/removed, even though bench_23yo_servo is
    the default during current lab testing.

Apnea pause thresholds are kept identical across both profiles (a missed
breath is a missed breath regardless of subject) — only HR/SpO2/thermal/
humidity differ, since those depend on the subject's physiology /
environment, not on the apnea-pause definition itself.
"""

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

VALID_PROFILES = ("bench_23yo_servo", "clinical_neonatal")
DEFAULT_PROFILE = "bench_23yo_servo"


@dataclass(frozen=True)
class ThresholdProfile:
    name: str
    description: str
    clinical_grade: bool

    # Apnea pause thresholds (seconds) — shared across profiles.
    pause_warning_sec: float
    pause_confirmed_sec: float
    pause_critical_sec: float

    # Heart rate thresholds (bpm)
    hr_bradycardia: float
    hr_moderate_bradycardia: float
    hr_severe_bradycardia: float

    # SpO2 thresholds (%)
    spo2_desaturation: float
    spo2_high_desaturation: float
    spo2_critical_desaturation: float

    # Thermal thresholds (deg C)
    target_air_temp_c: float
    heater_on_below_c: float
    heater_off_above_c: float
    high_temp_warning_c: float
    critical_high_temp_c: float
    low_temp_warning_c: float

    # Humidity thresholds (% RH)
    humidity_low_threshold: float
    humidity_high_threshold: float


BENCH_23YO_SERVO = ThresholdProfile(
    name="bench_23yo_servo",
    description=(
        "Lab bench testing profile: 23-year-old adult PPG signal + "
        "servo-actuated mechanical breathing simulator. NOT for clinical "
        "diagnosis — thresholds are tuned for adult resting physiology and "
        "a mechanical breathing rig, not a neonate."
    ),
    clinical_grade=False,
    pause_warning_sec=10.0,
    pause_confirmed_sec=20.0,
    pause_critical_sec=30.0,
    hr_bradycardia=50.0,
    hr_moderate_bradycardia=45.0,
    hr_severe_bradycardia=40.0,
    spo2_desaturation=92.0,
    spo2_high_desaturation=90.0,
    spo2_critical_desaturation=85.0,
    target_air_temp_c=23.0,
    heater_on_below_c=21.0,
    heater_off_above_c=25.0,
    high_temp_warning_c=28.0,
    critical_high_temp_c=32.0,
    low_temp_warning_c=18.0,
    humidity_low_threshold=20.0,
    humidity_high_threshold=80.0,
)

CLINICAL_NEONATAL = ThresholdProfile(
    name="clinical_neonatal",
    description=(
        "Real/final neonatal graduation-project profile. NOT clinically "
        "validated — for use only under qualified medical supervision."
    ),
    clinical_grade=True,
    pause_warning_sec=10.0,
    pause_confirmed_sec=20.0,
    pause_critical_sec=30.0,
    hr_bradycardia=100.0,
    hr_moderate_bradycardia=80.0,
    hr_severe_bradycardia=60.0,
    spo2_desaturation=88.0,
    spo2_high_desaturation=85.0,
    spo2_critical_desaturation=80.0,
    target_air_temp_c=36.5,
    heater_on_below_c=36.2,
    heater_off_above_c=36.7,
    high_temp_warning_c=37.5,
    critical_high_temp_c=38.0,
    low_temp_warning_c=35.5,
    humidity_low_threshold=40.0,
    humidity_high_threshold=70.0,
)

_PROFILES = {
    "bench_23yo_servo": BENCH_23YO_SERVO,
    "clinical_neonatal": CLINICAL_NEONATAL,
}


def resolve_profile_name(raw: str | None) -> str:
    """
    Validate a THRESHOLD_PROFILE string.

    - Missing (None/empty): silently default to bench_23yo_servo.
    - Present but invalid: fall back to bench_23yo_servo AND log a warning.
    - Valid: returned unchanged.
    """
    if not raw:
        return DEFAULT_PROFILE
    if raw in VALID_PROFILES:
        return raw
    logger.warning(
        f"[THRESHOLDS] Invalid THRESHOLD_PROFILE='{raw}' — falling back to "
        f"'{DEFAULT_PROFILE}'. Valid values: {VALID_PROFILES}"
    )
    return DEFAULT_PROFILE


def get_profile(name: str) -> ThresholdProfile:
    """Return the ThresholdProfile for a (already-validated) profile name."""
    return _PROFILES.get(name, BENCH_23YO_SERVO)
