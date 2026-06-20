"""
NeoGuard — Raw-Only Local ML Patient Timeline Seeder
========================================================================

Purpose
-------
This script writes ONLY raw telemetry timelines into LOCAL InfluxDB for the
NeoGuard demo cases S1ID, S2ID, S3ID, and S4ID.

It intentionally does NOT write:
- apnea_detection_events
- apnea_predictions
- sepsis_predictions

Correct demo workflow:
1. Run this script to seed raw telemetry only.
2. Run the timeline inference script to:
   - read raw telemetry from InfluxDB,
   - run apnea rule-based detection,
   - run the trained apnea prediction model on rolling 7.5-minute windows,
   - run the trained sepsis model on rolling 6-hour windows,
   - write model-generated outputs back to InfluxDB.
3. Show raw readings + generated outputs in InfluxDB/dashboard.

Measurements written by this script:
- patient_info
- physiological_vitals
- incubator_environment
- camera_respiration
- system_events       # phase markers only
- system_status

Measurements NOT written by this script:
- apnea_detection_events
- apnea_predictions
- sepsis_predictions

Usage
-----
From project root:

    python backend/dev_tools/seed_ml_patient_timelines.py --case all

Before running for a clean demo:

    python backend/dev_tools/delete_old_ml_timelines.py --confirm-delete
"""

import argparse
import json
import math
import random
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import SYNCHRONOUS


# =============================================================================
# Import backend config
# =============================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from backend import config  # noqa: E402

try:
    from backend.neoguard_config import cfg as _cfg  # noqa: E402
    DEFAULT_SOURCE_TAG = _cfg.DEMO_SOURCE_TAG
except Exception:  # pragma: no cover - config fallback
    DEFAULT_SOURCE_TAG = "committee_demo"


# =============================================================================
# Timeline definitions
# =============================================================================

@dataclass
class Phase:
    order: int
    name: str
    scenario: str
    duration_minutes: float
    expected_apnea: str
    expected_sepsis: str
    description: str


TIMELINES: Dict[str, Dict[str, Any]] = {
    "s1": {
        "default_patient_id": "S1ID",
        "title": "Baseline stable patient",
        "phases": [
            Phase(
                order=0,
                name="phase_00_baseline_stable",
                scenario="normal",
                duration_minutes=360,
                expected_apnea="low/no_pre_apnea",
                expected_sepsis="low",
                description=(
                    "Six-hour stable baseline only. Used as the control patient. "
                    "No prediction outputs are written by this seeder."
                ),
            ),
        ],
    },

    "s2": {
        "default_patient_id": "S2ID",
        "title": "Apnea progression patient",
        "phases": [
            Phase(
                order=0,
                name="phase_00_normal_baseline",
                scenario="normal",
                duration_minutes=30,
                expected_apnea="low/no_pre_apnea",
                expected_sepsis="not_target",
                description="Stable breathing baseline before apnea progression.",
            ),
            Phase(
                order=1,
                name="phase_01_medium_apnea",
                scenario="apnea_medium",
                duration_minutes=7.5,
                expected_apnea="medium/pre_apnea",
                expected_sepsis="not_target",
                description="Medium apnea-risk window with good-quality readings.",
            ),
            Phase(
                order=2,
                name="phase_02_normal_recovery",
                scenario="normal",
                duration_minutes=15,
                expected_apnea="low/no_pre_apnea",
                expected_sepsis="not_target",
                description="Recovery after medium apnea-risk window.",
            ),
            Phase(
                order=3,
                name="phase_03_high_apnea",
                scenario="apnea_high",
                duration_minutes=7.5,
                expected_apnea="high/pre_apnea",
                expected_sepsis="not_target",
                description=(
                    "High apnea-risk window. Raw pause values are strong enough "
                    "for rule-based apnea detection to evaluate later."
                ),
            ),
            Phase(
                order=4,
                name="phase_04_normal_recovery",
                scenario="normal",
                duration_minutes=15,
                expected_apnea="low/no_pre_apnea",
                expected_sepsis="not_target",
                description="Recovery after high apnea-risk window.",
            ),
            Phase(
                order=5,
                name="phase_05_recurrent_high_apnea",
                scenario="apnea_recurrent_high",
                duration_minutes=7.5,
                expected_apnea="high/pre_apnea",
                expected_sepsis="not_target",
                description="Recurrent high apnea-risk window with good-quality readings.",
            ),
        ],
    },

    "s3": {
        "default_patient_id": "S3ID",
        "title": "Gradual sepsis deterioration patient",
        "phases": [
            Phase(
                order=0,
                name="phase_00_normal_baseline",
                scenario="normal",
                duration_minutes=360,
                expected_apnea="low/no_pre_apnea",
                expected_sepsis="low",
                description="Six-hour stable baseline before sepsis progression.",
            ),
            Phase(
                order=1,
                name="phase_01_moderate_sepsis",
                scenario="sepsis_moderate",
                duration_minutes=360,
                expected_apnea="not_target",
                expected_sepsis="moderate",
                description="Moderate sepsis deterioration window.",
            ),
            Phase(
                order=2,
                name="phase_02_high_sepsis",
                scenario="sepsis_high",
                duration_minutes=360,
                expected_apnea="not_target",
                expected_sepsis="high",
                description="High sepsis deterioration window.",
            ),
            Phase(
                order=3,
                name="phase_03_critical_sepsis",
                scenario="sepsis_critical",
                duration_minutes=360,
                expected_apnea="not_target",
                expected_sepsis="critical",
                description="Critical sepsis deterioration window.",
            ),
        ],
    },

    "s4": {
        "default_patient_id": "S4ID",
        "title": "Composite apnea and physiological deterioration leading to sepsis",
        "phases": [
            Phase(
                order=0,
                name="phase_00_normal_baseline",
                scenario="normal",
                duration_minutes=360,
                expected_apnea="low/no_pre_apnea",
                expected_sepsis="low",
                description="Six-hour stable baseline before deterioration begins.",
            ),
            Phase(
                order=1,
                name="phase_01_low_apnea_risk",
                scenario="apnea_low",
                duration_minutes=7.5,
                expected_apnea="low/no_pre_apnea",
                expected_sepsis="not_target",
                description="Low apnea-risk window with good-quality readings.",
            ),
            Phase(
                order=2,
                name="phase_02_normal_recovery",
                scenario="normal",
                duration_minutes=15,
                expected_apnea="low/no_pre_apnea",
                expected_sepsis="not_target",
                description="Short recovery phase after low apnea-risk window.",
            ),
            Phase(
                order=3,
                name="phase_03_medium_apnea_risk",
                scenario="apnea_medium",
                duration_minutes=7.5,
                expected_apnea="medium/pre_apnea",
                expected_sepsis="not_target",
                description="Medium apnea-risk window with good-quality readings.",
            ),
            Phase(
                order=4,
                name="phase_04_high_apnea_risk",
                scenario="apnea_high",
                duration_minutes=7.5,
                expected_apnea="high/pre_apnea",
                expected_sepsis="not_target",
                description=(
                    "High apnea-risk window with HR instability, SpO2 drops, "
                    "and longer pauses for rule-based detection evaluation."
                ),
            ),
            Phase(
                order=5,
                name="phase_05_cardiorespiratory_deterioration",
                scenario="cardiorespiratory_deterioration",
                duration_minutes=120,
                expected_apnea="medium/pre_apnea",
                expected_sepsis="early_warning/moderate",
                description=(
                    "Two-hour physiological deterioration: HR/RR increase, "
                    "SpO2 decreases, and temperature begins rising."
                ),
            ),
            Phase(
                order=6,
                name="phase_06_moderate_sepsis",
                scenario="sepsis_moderate",
                duration_minutes=360,
                expected_apnea="not_target",
                expected_sepsis="moderate",
                description="Moderate sepsis-risk window.",
            ),
            Phase(
                order=7,
                name="phase_07_high_sepsis",
                scenario="sepsis_high",
                duration_minutes=360,
                expected_apnea="not_target",
                expected_sepsis="high",
                description="High sepsis-risk window.",
            ),
            Phase(
                order=8,
                name="phase_08_critical_sepsis",
                scenario="sepsis_critical",
                duration_minutes=360,
                expected_apnea="not_target",
                expected_sepsis="critical",
                description="Critical sepsis-risk window.",
            ),
        ],
    },
}


# =============================================================================
# Helpers
# =============================================================================

def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def noise(amount: float) -> float:
    return random.uniform(-amount, amount)


def utc_flux_time(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def choose_interval_seconds(
    duration_minutes: float,
    short_interval: int,
    long_interval: int,
) -> int:
    """
    Short apnea phases need denser sampling.
    Long sepsis phases use lower-frequency sampling.
    """
    if duration_minutes <= 30:
        return short_interval
    return long_interval


def make_timestamps(
    start_time: datetime,
    end_time: datetime,
    interval_seconds: int,
    include_start: bool,
) -> List[datetime]:
    timestamps: List[datetime] = []
    current = start_time if include_start else start_time + timedelta(seconds=interval_seconds)

    while current <= end_time:
        timestamps.append(current)
        current += timedelta(seconds=interval_seconds)

    if not timestamps or timestamps[-1] < end_time:
        timestamps.append(end_time)

    return timestamps


def require_local_influx(allow_remote: bool = False) -> None:
    if allow_remote:
        return

    url = str(config.INFLUX_URL).lower()
    is_local = "localhost" in url or "127.0.0.1" in url or "0.0.0.0" in url

    if not is_local:
        raise SystemExit(
            f"\nRefusing to run because InfluxDB URL does not look local:\n"
            f"  {config.INFLUX_URL}\n\n"
            f"This raw timeline script is intended for LOCAL testing.\n"
            f"To allow remote writing anyway, run with:\n"
            f"  --allow-remote\n"
        )


# =============================================================================
# Synthetic clean-quality raw telemetry generation
# =============================================================================

def generate_record(scenario: str, progress: float) -> Dict[str, Any]:
    """
    Generates one raw telemetry record.

    Important:
    - No bad-quality scenario.
    - No missing values.
    - All camera/PPG readings are assumed valid.
    - No model labels are generated here.
    """

    signal_quality_score = 0.95
    breathing_detected = True

    if scenario == "normal":
        heart_rate = 135 + noise(4)
        spo2 = 97 + noise(0.8)
        respiration_rate = 40 + noise(3)
        skin_temp = 36.6 + noise(0.15)
        max_pause_sec = random.uniform(0, 2)
        breathing_detected = True
        signal_quality_score = 0.96

    elif scenario == "apnea_low":
        heart_rate = 132 + noise(5)
        spo2 = 96.5 + noise(1)
        respiration_rate = 38 + noise(4)
        skin_temp = 36.6 + noise(0.15)
        max_pause_sec = random.uniform(1, 5)
        breathing_detected = max_pause_sec < 5
        signal_quality_score = 0.96

    elif scenario == "apnea_medium":
        # Pre-apnea pattern: RR drops, pauses increase, HR/SpO2 begin to degrade.
        wave = 0.5 + 0.5 * math.sin(progress * math.pi * 6)

        heart_rate = 128 - 20 * progress - 5 * wave + noise(5)
        spo2 = 96 - 6 * progress - 2 * wave + noise(1.0)
        respiration_rate = 38 - 16 * progress - 4 * wave + noise(4)
        skin_temp = 36.6 + noise(0.15)
        max_pause_sec = random.uniform(6, 14)
        breathing_detected = max_pause_sec < 8
        signal_quality_score = 0.95

    elif scenario == "apnea_high":
        # Strong apnea pattern for detection + prediction evaluation.
        # Reaches >=20 sec pauses so the later rule-based detection runner can
        # generate apnea events when it reads this raw timeline.
        wave = 0.5 + 0.5 * math.sin(progress * math.pi * 10)

        heart_rate = 115 - 35 * progress - 16 * wave + noise(4)
        spo2 = 94 - 10 * progress - 5 * wave + noise(1.2)
        respiration_rate = 34 - 24 * progress - 8 * wave + noise(4)
        skin_temp = 36.6 + noise(0.15)
        max_pause_sec = random.uniform(18, 26)
        breathing_detected = False
        signal_quality_score = 0.94

    elif scenario == "apnea_recurrent_high":
        wave = 0.5 + 0.5 * math.sin(progress * math.pi * 12)

        heart_rate = 112 - 30 * progress - 16 * wave + noise(4)
        spo2 = 93 - 10 * progress - 5 * wave + noise(1.2)
        respiration_rate = 32 - 24 * progress - 7 * wave + noise(4)
        skin_temp = 36.6 + noise(0.15)
        max_pause_sec = random.uniform(20, 30)
        breathing_detected = False
        signal_quality_score = 0.94

    elif scenario == "cardiorespiratory_deterioration":
        # Transitional physiology: not necessarily full sepsis yet, but enough
        # trend change for sepsis prediction to start rising once the 6-hour
        # window includes enough deterioration.
        heart_rate = 135 + 35 * progress + noise(6)
        spo2 = 97 - 8 * progress + noise(1.2)
        respiration_rate = 40 + 20 * progress + noise(5)
        skin_temp = 36.7 + 0.8 * progress + noise(0.2)
        max_pause_sec = random.uniform(3, 10)
        breathing_detected = max_pause_sec < 7
        signal_quality_score = 0.95

    elif scenario == "sepsis_moderate":
        heart_rate = 135 + 20 * progress + noise(6)
        spo2 = 97 - 4 * progress + noise(1)
        respiration_rate = 40 + 12 * progress + noise(5)
        skin_temp = 36.6 + 0.8 * progress + noise(0.2)
        max_pause_sec = random.uniform(0, 5)
        breathing_detected = True
        signal_quality_score = 0.95

    elif scenario == "sepsis_high":
        heart_rate = 145 + 35 * progress + noise(8)
        spo2 = 96 - 8 * progress + noise(1.5)
        respiration_rate = 45 + 22 * progress + noise(6)
        skin_temp = 37.0 + 1.3 * progress + noise(0.25)
        max_pause_sec = random.uniform(0, 6)
        breathing_detected = True
        signal_quality_score = 0.94

    elif scenario == "sepsis_critical":
        heart_rate = 155 + 45 * progress + noise(10)
        spo2 = 94 - 12 * progress + noise(2)
        respiration_rate = 50 + 32 * progress + noise(8)
        skin_temp = 37.5 + 1.7 * progress + noise(0.3)
        max_pause_sec = random.uniform(0, 8)
        breathing_detected = True
        signal_quality_score = 0.93

    else:
        raise ValueError(f"Unknown scenario: {scenario}")

    heart_rate = clamp(float(heart_rate), 30, 220)
    spo2 = clamp(float(spo2), 50, 100)
    respiration_rate = clamp(float(respiration_rate), 0, 100)
    skin_temp = clamp(float(skin_temp), 30, 42)

    air_temp = clamp(skin_temp + noise(0.15), 30, 42)
    humidity = clamp(50 + noise(4), 0, 100)

    return {
        "heart_rate": heart_rate,
        "spo2": spo2,
        "respiration_rate": respiration_rate,
        "skin_temp": skin_temp,
        "air_temp": air_temp,
        "humidity": humidity,
        "breathing_detected": bool(breathing_detected),
        "max_pause_sec": float(max_pause_sec),
        "time_since_last_breath_sec": float(max_pause_sec),
        "signal_quality_score": float(signal_quality_score),
    }


# =============================================================================
# Point builders using clean schema, raw-only
# =============================================================================

def common_tags(
    patient_id: str,
    incubator_id: str,
    timeline_id: str,
    case_name: str,
    phase: Phase,
    source: str,
) -> Dict[str, str]:
    return {
        "patient_id": patient_id,
        "incubator_id": incubator_id,
        "test_mode": "true",
        "test_type": "ml_timeline",
        # source isolates these seeded demo points from live sensor data so
        # demo-mode ML reads only this timeline and live latest never shows it.
        "source": source,
        "timeline_id": timeline_id,
        "case_name": case_name,
        "phase_name": phase.name,
        "phase_order": f"{phase.order:02d}",
        "scenario": phase.scenario,
        # These are only expected/demo metadata.
        # They are NOT model predictions.
        "expected_apnea": phase.expected_apnea,
        "expected_sepsis": phase.expected_sepsis,
    }


def apply_tags(point: Point, tags: Dict[str, str]) -> Point:
    for key, value in tags.items():
        point = point.tag(key, str(value))
    return point


def make_patient_info_point(
    timestamp: datetime,
    patient_id: str,
    incubator_id: str,
    timeline_id: str,
    case_name: str,
    source: str,
) -> Point:
    return (
        Point("patient_info")
        .tag("patient_id", patient_id)
        .tag("incubator_id", incubator_id)
        .tag("test_mode", "true")
        .tag("test_type", "ml_timeline")
        .tag("source", source)
        .tag("timeline_id", timeline_id)
        .tag("case_name", case_name)
        .field("name", patient_id)
        .field("date_of_birth", "2026-05-01")
        .field("weight_kg", 1.8)
        .time(timestamp, WritePrecision.NS)
    )


def make_continuous_points(
    record: Dict[str, Any],
    timestamp: datetime,
    patient_id: str,
    incubator_id: str,
    timeline_id: str,
    case_name: str,
    phase: Phase,
    source: str,
) -> List[Point]:
    tags = common_tags(patient_id, incubator_id, timeline_id, case_name, phase, source)

    return [
        # 1. physiological_vitals
        apply_tags(Point("physiological_vitals"), tags)
        .field("heart_rate", float(record["heart_rate"]))
        .field("spo2", float(record["spo2"]))
        .field("respiration_rate", float(record["respiration_rate"]))
        .field("skin_temp", float(record["skin_temp"]))
        .field("breathing_detected", bool(record["breathing_detected"]))
        .field("time_since_last_breath_sec", float(record["time_since_last_breath_sec"]))
        .field("max_pause_sec", float(record["max_pause_sec"]))
        .time(timestamp, WritePrecision.NS),

        # 2. incubator_environment
        apply_tags(Point("incubator_environment"), tags)
        .field("air_temp", float(record["air_temp"]))
        .field("humidity", float(record["humidity"]))
        .field("heater_status", "auto")
        .field("humidifier_status", "auto")
        .field("fan_status", "on")
        .time(timestamp, WritePrecision.NS),

        # 3. camera_respiration
        apply_tags(Point("camera_respiration"), tags)
        .tag("sensor_id", "camera_rr_01")
        .tag("signal_quality", "good" if record["signal_quality_score"] >= 0.8 else "unknown")
        .field("mean_rr", float(record["respiration_rate"]))
        .field("respiration_rate", float(record["respiration_rate"]))
        .field("time_since_last_breath_sec", float(record["time_since_last_breath_sec"]))
        .field("max_pause_sec", float(record["max_pause_sec"]))
        .field("breathing_detected", bool(record["breathing_detected"]))
        .time(timestamp, WritePrecision.NS),

        # 4. system_status
        apply_tags(Point("system_status"), tags)
        .field("camera_respiration_status", "online")
        .field("ppg_status", "online")
        .field("temperature_sensor_status", "online")
        .field("database_status", "connected")
        .field("hardware_mode", "local_ml_timeline_raw_only")
        .time(timestamp, WritePrecision.NS),
    ]


def make_phase_marker_point(
    timestamp: datetime,
    patient_id: str,
    incubator_id: str,
    timeline_id: str,
    case_name: str,
    phase: Phase,
    marker_type: str,
    source: str,
) -> Point:
    """
    Writes a system_events marker for start/end of each phase.
    This is NOT a prediction or detection output.
    """
    tags = common_tags(patient_id, incubator_id, timeline_id, case_name, phase, source)

    details = {
        "phase_order": phase.order,
        "phase_name": phase.name,
        "scenario": phase.scenario,
        "duration_minutes": phase.duration_minutes,
        "expected_apnea": phase.expected_apnea,
        "expected_sepsis": phase.expected_sepsis,
        "marker_type": marker_type,
        "raw_only": True,
        "note": (
            "This marker describes the intended demo phase. "
            "It is not a model-generated prediction."
        ),
    }

    return (
        apply_tags(Point("system_events"), tags)
        .tag("event_type", f"TIMELINE_{marker_type.upper()}")
        .tag("severity", "Normal")
        .field("message", phase.description)
        .field("details_json", json.dumps(details))
        .time(timestamp, WritePrecision.NS)
    )


# =============================================================================
# Timeline build/write/read
# =============================================================================

def build_timeline_points(
    case_name: str,
    patient_id: str,
    incubator_id: str,
    timeline_id: str,
    end_time: datetime,
    short_interval: int,
    long_interval: int,
    source: str,
) -> Dict[str, Any]:
    timeline_def = TIMELINES[case_name]
    phases: List[Phase] = timeline_def["phases"]

    total_duration = sum(
        (timedelta(minutes=p.duration_minutes) for p in phases),
        timedelta(),
    )

    timeline_start = end_time - total_duration
    current_start = timeline_start

    all_points: List[Point] = [
        make_patient_info_point(
            timestamp=timeline_start,
            patient_id=patient_id,
            incubator_id=incubator_id,
            timeline_id=timeline_id,
            case_name=case_name,
            source=source,
        )
    ]

    phase_summaries: List[Dict[str, Any]] = []

    for phase_index, phase in enumerate(phases):
        phase_duration = timedelta(minutes=phase.duration_minutes)
        phase_end = current_start + phase_duration

        interval_seconds = choose_interval_seconds(
            duration_minutes=phase.duration_minutes,
            short_interval=short_interval,
            long_interval=long_interval,
        )

        timestamps = make_timestamps(
            start_time=current_start,
            end_time=phase_end,
            interval_seconds=interval_seconds,
            include_start=(phase_index == 0),
        )

        all_points.append(
            make_phase_marker_point(
                timestamp=current_start,
                patient_id=patient_id,
                incubator_id=incubator_id,
                timeline_id=timeline_id,
                case_name=case_name,
                phase=phase,
                marker_type="phase_start",
                source=source,
            )
        )

        for index, timestamp in enumerate(timestamps):
            progress = index / max(1, len(timestamps) - 1)
            record = generate_record(phase.scenario, progress)

            all_points.extend(
                make_continuous_points(
                    record=record,
                    timestamp=timestamp,
                    patient_id=patient_id,
                    incubator_id=incubator_id,
                    timeline_id=timeline_id,
                    case_name=case_name,
                    phase=phase,
                    source=source,
                )
            )

        all_points.append(
            make_phase_marker_point(
                timestamp=phase_end,
                patient_id=patient_id,
                incubator_id=incubator_id,
                timeline_id=timeline_id,
                case_name=case_name,
                phase=phase,
                marker_type="phase_end",
                source=source,
            )
        )

        phase_summaries.append(
            {
                "order": phase.order,
                "name": phase.name,
                "scenario": phase.scenario,
                "start": current_start,
                "end": phase_end,
                "duration_minutes": phase.duration_minutes,
                "expected_apnea": phase.expected_apnea,
                "expected_sepsis": phase.expected_sepsis,
                "interval_seconds": interval_seconds,
            }
        )

        current_start = phase_end

    return {
        "points": all_points,
        "timeline_start": timeline_start,
        "timeline_end": end_time,
        "phase_summaries": phase_summaries,
        "title": timeline_def["title"],
    }


def read_back_counts(
    client: InfluxDBClient,
    bucket: str,
    org: str,
    patient_id: str,
    timeline_id: str,
    source: str,
    start_time: datetime,
    end_time: datetime,
) -> List[Dict[str, Any]]:
    query = f'''
from(bucket: "{bucket}")
  |> range(start: {utc_flux_time(start_time)}, stop: {utc_flux_time(end_time + timedelta(minutes=1))})
  |> filter(fn: (r) => r["test_type"] == "ml_timeline")
  |> filter(fn: (r) => r["patient_id"] == "{patient_id}")
  |> filter(fn: (r) => r["source"] == "{source}")
  |> filter(fn: (r) => r["timeline_id"] == "{timeline_id}")
  |> group(columns: ["_measurement", "_field"])
  |> count(column: "_value")
  |> keep(columns: ["_measurement", "_field", "_value"])
'''

    tables = client.query_api().query(query, org=org)

    rows: List[Dict[str, Any]] = []

    for table in tables:
        for record in table.records:
            rows.append(
                {
                    "measurement": record.values.get("_measurement"),
                    "field": record.values.get("_field"),
                    "count": record.get_value(),
                }
            )

    return rows


def read_forbidden_measurements(
    client: InfluxDBClient,
    bucket: str,
    org: str,
    patient_id: str,
    timeline_id: str,
    start_time: datetime,
    end_time: datetime,
) -> List[str]:
    """
    Safety check: this raw-only seeder must not write prediction or event outputs.
    """
    forbidden = [
        "apnea_detection_events",
        "apnea_predictions",
        "sepsis_predictions",
    ]

    measurement_filters = " or ".join(
        [f'r["_measurement"] == "{m}"' for m in forbidden]
    )

    query = f'''
from(bucket: "{bucket}")
  |> range(start: {utc_flux_time(start_time)}, stop: {utc_flux_time(end_time + timedelta(minutes=1))})
  |> filter(fn: (r) => r["test_type"] == "ml_timeline")
  |> filter(fn: (r) => r["patient_id"] == "{patient_id}")
  |> filter(fn: (r) => r["timeline_id"] == "{timeline_id}")
  |> filter(fn: (r) => {measurement_filters})
  |> group(columns: ["_measurement"])
  |> count(column: "_value")
  |> keep(columns: ["_measurement", "_value"])
'''
    tables = client.query_api().query(query, org=org)

    found: List[str] = []

    for table in tables:
        for record in table.records:
            measurement = record.values.get("_measurement")
            if measurement:
                found.append(str(measurement))

    return sorted(set(found))


def seed_timeline_case(
    case_name: str,
    patient_id: str = None,
    source: str = None,
    timeline_id: str = None,
    incubator_id: str = None,
    short_interval: int = 3,
    long_interval: int = 60,
    allow_remote: bool = False,
) -> Dict[str, Any]:
    """
    Build and write ONE raw-only demo timeline, then return structured
    metadata. This is the single seeding entry point reused by both the CLI
    and the demo API routes (no subprocess, no duplicated logic).

    It writes ONLY raw telemetry + phase markers — never apnea/sepsis
    predictions or detection events. Returns:
      case_name, patient_id, incubator_id, source, timeline_id,
      timeline_start, timeline_end, points_written, title,
      phase_summaries, read_counts, forbidden_found.
    """
    if case_name not in TIMELINES:
        raise ValueError(f"Unknown demo case: {case_name}")

    if not config.INFLUX_TOKEN:
        raise RuntimeError("INFLUX_TOKEN or INFLUXDB_TOKEN is not set in your .env.")

    require_local_influx(allow_remote=allow_remote)

    timeline_def = TIMELINES[case_name]
    patient_id = patient_id or timeline_def["default_patient_id"]
    incubator_id = incubator_id or f"incubator_{patient_id}"
    source = source or DEFAULT_SOURCE_TAG

    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    timeline_id = timeline_id or f"{patient_id}_{case_name}_{run_stamp}"

    end_time = datetime.now(timezone.utc)

    result = build_timeline_points(
        case_name=case_name,
        patient_id=patient_id,
        incubator_id=incubator_id,
        timeline_id=timeline_id,
        end_time=end_time,
        short_interval=short_interval,
        long_interval=long_interval,
        source=source,
    )

    points: List[Point] = result["points"]

    client = InfluxDBClient(
        url=config.INFLUX_URL,
        token=config.INFLUX_TOKEN,
        org=config.INFLUX_ORG,
    )

    try:
        write_api = client.write_api(write_options=SYNCHRONOUS)
        write_api.write(
            bucket=config.INFLUX_BUCKET,
            org=config.INFLUX_ORG,
            record=points,
        )

        read_counts = read_back_counts(
            client=client,
            bucket=config.INFLUX_BUCKET,
            org=config.INFLUX_ORG,
            patient_id=patient_id,
            timeline_id=timeline_id,
            source=source,
            start_time=result["timeline_start"],
            end_time=result["timeline_end"],
        )

        forbidden_found = read_forbidden_measurements(
            client=client,
            bucket=config.INFLUX_BUCKET,
            org=config.INFLUX_ORG,
            patient_id=patient_id,
            timeline_id=timeline_id,
            start_time=result["timeline_start"],
            end_time=result["timeline_end"],
        )

    finally:
        client.close()

    return {
        "case_name": case_name,
        "title": result["title"],
        "patient_id": patient_id,
        "incubator_id": incubator_id,
        "source": source,
        "timeline_id": timeline_id,
        "timeline_start": result["timeline_start"],
        "timeline_end": result["timeline_end"],
        "points_written": len(points),
        "phase_summaries": result["phase_summaries"],
        "read_counts": read_counts,
        "forbidden_found": forbidden_found,
    }


def seed_case(args: argparse.Namespace, case_name: str) -> None:
    """CLI wrapper: seed one case via seed_timeline_case() and print a report."""
    result = seed_timeline_case(
        case_name=case_name,
        patient_id=args.patient_id,
        source=args.source,
        timeline_id=args.timeline_id,
        incubator_id=args.incubator_id,
        short_interval=args.short_interval,
        long_interval=args.long_interval,
        allow_remote=args.allow_remote,
    )

    patient_id = result["patient_id"]
    incubator_id = result["incubator_id"]
    timeline_id = result["timeline_id"]
    source = result["source"]
    read_counts = result["read_counts"]
    forbidden_found = result["forbidden_found"]

    print("\n============================================================")
    print("RAW-ONLY LOCAL ML PATIENT TIMELINE SEEDED")
    print("============================================================")
    print(f"Case:          {case_name}")
    print(f"Title:         {result['title']}")
    print(f"Patient ID:    {patient_id}")
    print(f"Incubator ID:  {incubator_id}")
    print(f"Source:        {source}")
    print(f"Timeline ID:   {timeline_id}")
    print(f"Start UTC:     {result['timeline_start'].isoformat()}")
    print(f"End UTC:       {result['timeline_end'].isoformat()}")
    print(f"Influx URL:    {config.INFLUX_URL}")
    print(f"Influx Org:    {config.INFLUX_ORG}")
    print(f"Influx Bucket: {config.INFLUX_BUCKET}")
    print(f"Points stored: {result['points_written']}")
    print("============================================================")

    print("\nPHASE SUMMARY")
    print("------------------------------------------------------------")
    for phase in result["phase_summaries"]:
        print(
            f"{phase['order']:02d} | {phase['name']} | {phase['scenario']} | "
            f"{phase['start'].isoformat()} → {phase['end'].isoformat()} | "
            f"expected_apnea={phase['expected_apnea']} | "
            f"expected_sepsis={phase['expected_sepsis']}"
        )

    print("\nREAD-BACK VERIFICATION")
    print("------------------------------------------------------------")
    if not read_counts:
        print("No points read back. Check bucket, org, or time range.")
    else:
        for row in read_counts:
            measurement = str(row.get("measurement") or "unknown_measurement")
            field = str(row.get("field") or "unknown_field")
            count = row.get("count", 0)

            print(
                f"measurement={measurement:<28} "
                f"field={field:<35} "
                f"count={count}"
            )

    print("\nRAW-ONLY SAFETY CHECK")
    print("------------------------------------------------------------")
    if forbidden_found:
        print("WARNING: forbidden prediction/event measurements were found:")
        for measurement in forbidden_found:
            print(f"  - {measurement}")
        print("This means old data may still exist or the script was modified incorrectly.")
    else:
        print("OK: no apnea_predictions, sepsis_predictions, or apnea_detection_events were written.")

    print("\nInfluxDB query — full raw vitals graph:")
    print("------------------------------------------------------------")
    print(f'''
from(bucket: "{config.INFLUX_BUCKET}")
  |> range(start: {utc_flux_time(result["timeline_start"])}, stop: {utc_flux_time(result["timeline_end"] + timedelta(minutes=1))})
  |> filter(fn: (r) => r["test_type"] == "ml_timeline")
  |> filter(fn: (r) => r["patient_id"] == "{patient_id}")
  |> filter(fn: (r) => r["timeline_id"] == "{timeline_id}")
  |> filter(fn: (r) => r["_measurement"] == "physiological_vitals")
  |> filter(fn: (r) =>
    r["_field"] == "heart_rate" or
    r["_field"] == "spo2" or
    r["_field"] == "respiration_rate" or
    r["_field"] == "skin_temp"
  )
'''.strip())

    print("\nInfluxDB query — phase markers:")
    print("------------------------------------------------------------")
    print(f'''
from(bucket: "{config.INFLUX_BUCKET}")
  |> range(start: {utc_flux_time(result["timeline_start"])}, stop: {utc_flux_time(result["timeline_end"] + timedelta(minutes=1))})
  |> filter(fn: (r) => r["test_type"] == "ml_timeline")
  |> filter(fn: (r) => r["patient_id"] == "{patient_id}")
  |> filter(fn: (r) => r["timeline_id"] == "{timeline_id}")
  |> filter(fn: (r) => r["_measurement"] == "system_events")
  |> keep(columns: ["_time", "patient_id", "timeline_id", "phase_name", "phase_order", "scenario", "expected_apnea", "expected_sepsis", "event_type", "_field", "_value"])
'''.strip())


def main() -> None:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--case",
        required=True,
        choices=["s1", "s2", "s3", "s4", "all"],
        help="Which patient timeline to seed.",
    )

    parser.add_argument(
        "--patient-id",
        default=None,
        help="Optional patient ID override. Do not use with --case all.",
    )

    parser.add_argument(
        "--use-active-patient",
        action="store_true",
        help=(
            "Seed for the configured active config.PATIENT_ID instead of the "
            "case default (S1ID/S2ID/S3ID/S4ID). Not allowed with --case all."
        ),
    )

    parser.add_argument(
        "--source",
        default=DEFAULT_SOURCE_TAG,
        help=(
            "Value for the Influx 'source' tag written on every seeded point. "
            f"Defaults to config DEMO_SOURCE_TAG ('{DEFAULT_SOURCE_TAG}')."
        ),
    )

    parser.add_argument(
        "--incubator-id",
        default=None,
        help="Optional incubator ID override.",
    )

    parser.add_argument(
        "--timeline-id",
        default=None,
        help="Optional timeline ID override. Do not use with --case all.",
    )

    parser.add_argument(
        "--short-interval",
        type=int,
        default=3,
        help="Interval in seconds for short phases such as apnea windows.",
    )

    parser.add_argument(
        "--long-interval",
        type=int,
        default=60,
        help="Interval in seconds for long phases such as sepsis windows.",
    )

    parser.add_argument(
        "--allow-remote",
        action="store_true",
        help="Allow writing to non-local InfluxDB. By default this script requires local InfluxDB.",
    )

    args = parser.parse_args()

    if not config.INFLUX_TOKEN:
        raise SystemExit("INFLUX_TOKEN or INFLUXDB_TOKEN is not set in your .env.")

    # --use-active-patient seeds for the configured active PATIENT_ID. It is
    # mutually exclusive with --case all (all cases for one active patient
    # would overlap and confuse the demo) and with an explicit --patient-id.
    if args.use_active_patient:
        if args.case == "all":
            raise SystemExit(
                "--use-active-patient is not allowed with --case all. "
                "All cases for the same active patient would overlap. "
                "Seed one case at a time."
            )
        if args.patient_id:
            raise SystemExit(
                "--use-active-patient and --patient-id are mutually exclusive."
            )
        args.patient_id = config.PATIENT_ID

    require_local_influx(allow_remote=args.allow_remote)

    print(f"InfluxDB URL:    {config.INFLUX_URL}")
    print(f"InfluxDB Org:    {config.INFLUX_ORG}")
    print(f"InfluxDB Bucket: {config.INFLUX_BUCKET}")
    print("Mode:            RAW-ONLY local ML timeline seeding")
    print("Important:       This script does NOT write model predictions or detection events.")
    print()

    if args.case == "all":
        if args.patient_id or args.timeline_id:
            raise SystemExit(
                "--patient-id and --timeline-id are not allowed with --case all. "
                "Run one case at a time if you need custom IDs."
            )

        for case_name in ["s1", "s2", "s3", "s4"]:
            seed_case(args, case_name)
    else:
        seed_case(args, args.case)


if __name__ == "__main__":
    main()
