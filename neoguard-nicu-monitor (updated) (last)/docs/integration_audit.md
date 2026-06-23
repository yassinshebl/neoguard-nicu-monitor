# NeoGuard Integration Audit & Architecture Reference

This document records the system architecture, InfluxDB measurements, ML model specifications, API contracts, and frontend interfaces.

---

## 1. Project Directory Structure

```text
neoguard-nicu-monitor/
├── backend/
│   ├── main.py                          # FastAPI entrypoint with lifespan control loop
│   ├── config.py                        # InfluxDB connection settings (from .env)
│   ├── neoguard_config.py               # Central configuration singleton (all thresholds)
│   ├── actuators/
│   │   └── driver.py                    # HAL: SimulationDriver / RaspberryPiGPIODriver
│   ├── control/
│   │   ├── system_loop.py               # Background control loop (3s tick interval)
│   │   ├── system_state.py              # Module-level singleton instances
│   │   ├── apnea_prevention.py          # SVS + Rescue vibration state machine
│   │   ├── breathing_monitor.py         # Rolling-window respiration monitor
│   │   ├── thermal_controller.py        # Heater/fan hysteresis controller
│   │   ├── humidity_monitor.py          # Humidifier hysteresis controller
│   │   └── sepsis_advisory.py           # Sepsis risk classification evaluator
│   ├── ml/
│   │   ├── apnea_detection_service.py   # Rule-based live apnea detection v3
│   │   ├── apnea_service.py             # ML apnea prediction (Random Forest)
│   │   ├── sepsis_service.py            # ML sepsis prediction (Ridge Regression)
│   │   ├── feature_extraction.py        # Time-series feature engineering
│   │   └── model_loader.py             # Pickle model loader
│   ├── db/
│   │   ├── influx_client.py             # InfluxDB query/write client
│   │   └── event_logger.py              # System event write + query
│   ├── routes/                          # FastAPI REST API endpoints
│   └── tests/                           # 165 automated tests (pytest)
├── frontend/                            # React + Vite + TypeScript dashboard
├── pi_services/
│   ├── camera/camera_respiration_service.py  # Camera marker tracking → InfluxDB
│   └── svs/audio_svs_controller.py           # I2S → 4x MAX98357A → 4x LRA actuators
├── sensor_writer_influx.py              # Pi sensor → InfluxDB telemetry stream
└── data_writer.py                       # PC-side data simulator
```

---

## 2. InfluxDB Measurement Schema

### Physiological Data Measurements

| Measurement | Source | Tags | Fields |
|:------------|:-------|:-----|:-------|
| `physiological_vitals` | `data_writer.py` (simulator) | `patient_id`, `incubator_id` | `heart_rate`, `spo2`, `respiration_rate`, `skin_temp` |
| `sensor_data` | `sensor_writer_influx.py` (Pi hardware) | `sensor_id`, `patient_id` | `sensor_type`, `reading`, `unit`, `sensor_state` |
| `incubator_environment` | `data_writer.py` (simulator) | `incubator_id` | `air_temp`, `humidity` |
| `incubator` | `sensor_writer_influx.py` (Pi hardware) | `incubator_id` | `temperature`, `humidity`, `status`, `patient_id` |

### ML Prediction Measurements

| Measurement | Tags | Fields |
|:------------|:-----|:-------|
| `apnea_predictions` | `patient_id`, `model_name`, `model_version` | `prediction`, `probability`, `status`, `threshold_used`, `feature_quality_json`, `data_source`, `demo_mode`, *(opt)* `timeline_id`, `case_name` |
| `sepsis_predictions` | `patient_id`, `model_name`, `model_version` | `score`, `percentage`, `risk_level`, `recommendation`, `contributors_json`, `feature_quality_json`, `data_source`, `demo_mode`, *(opt)* `timeline_id`, `case_name` |

> **Committee demo metadata.** Predictions carry `data_source` (`"live"` /
> `"committee_demo"`) and `demo_mode` (bool) on every write; `timeline_id` and
> `case_name` are written only for demo predictions. Live predictions are
> `data_source="live"`, `demo_mode=false`.

### Committee Demo Mode tags (seeded raw timelines)

Demo timelines written by `seed_ml_patient_timelines.py` add these tags to the raw
measurements (`physiological_vitals`, `incubator_environment`, `camera_respiration`,
`system_status`, `system_events`, `patient_info`):

| Tag | Value | Purpose |
|:----|:------|:--------|
| `source` | `committee_demo` | Isolates demo data from live sensor data |
| `timeline_id` | unique per seed run | Isolates a new demo run from an older one |
| `test_mode` / `test_type` | `true` / `ml_timeline` | Marks seeded test data |

Live latest/window queries exclude `source=committee_demo` and `test_mode=true`, so
seeded data never appears as live readings. See
[`committee_demo_mode.md`](committee_demo_mode.md).

### Detection & Control Measurements

| Measurement | Tags | Fields |
|:------------|:-----|:-------|
| `apnea_detection_events` | `patient_id`, `detection_class`, `severity` | `confirmed_apnea`, `critical_event`, `rescue_action_requested`, `is_actionable`, `max_pause_sec`, `min_hr`, `min_spo2`, `reasons_json`, `recommended_action` |
| `system_events` | `patient_id`, `event_type`, `severity` | `message`, `details_json` |

### Data Normalization

The backend InfluxDB client (`influx_client.py`) queries both simulator and Pi hardware measurement schemas and outputs a unified dictionary. Sensor values that are unavailable are returned as `None` (not hardcoded defaults):

```json
{
  "patient_id": "baby_01",
  "timestamp": "2026-06-14T...",
  "heart_rate": 142.0,
  "spo2": 97.0,
  "respiration_rate": 45.0,
  "skin_temp": 36.8,
  "air_temp": null,
  "humidity": null
}
```

---

## 3. ML Model Specifications

### 3.1 Apnea Model (`best_model2_complete_case.pkl`)

| Property | Value |
|:---------|:------|
| **Algorithm** | Random Forest Classifier |
| **Required Window** | 7.5 minutes (~90 samples at 5s interval) |
| **Run Frequency** | Every 60 seconds (configurable) |
| **Input Features** | Window statistics (mean, std, min, max) of HR, RR, SpO₂, RRI, IBI, bradycardia counts, breathing pauses |
| **Output** | Binary classification (`pre_apnea` / `inter_apnea`), probability, risk level |
| **Risk Thresholds** | `≥0.70` = High, `≥0.30` = Medium, `<0.30` = Low |
| **Action** | Medium/High → triggers SVS prevention vibration |

### 3.2 Sepsis Model (`best_sepsis_risk_regressor.pkl`)

| Property | Value |
|:---------|:------|
| **Algorithm** | Ridge Regression |
| **Required Window** | 360 minutes (6 hours) |
| **Run Frequency** | Every 300 seconds (configurable) |
| **Input Features** | Shared physiological stats + sepsis-specific 6h burdens |
| **Output** | Continuous score (0–1), percentage (0–100%), risk level, clinical recommendation |
| **Risk Thresholds** | `≥80%` = Critical, `≥60%` = High, `≥30%` = Moderate, `<30%` = Low |
| **Action** | Advisory only — no physical actuator |

### 3.3 Apnea Detection Rules Engine (camera-only)

| Property | Value |
|:---------|:------|
| **Algorithm** | Stateless pause-threshold rules (4 priority levels) |
| **Run Frequency** | Every system loop tick (3 seconds) |
| **Input** | Camera-derived breathing pause **only**. HR/SpO₂/RR are stored/displayed but NOT used for detection |
| **Output** | `detection_class`, `rescue_action_requested`, `is_actionable`, `data_quality`, clinical reasons |
| **Priority** | 1: `critical_event` (≥30s) → 2: `apnea_event` (≥20s) → 3: `warning_pause` (≥10s) → 4: `no_apnea` |
| **Action** | `critical_event`/`apnea_event` → triggers rescue vibration |

> **CAMERA-ONLY:** bradycardia / desaturation / short-pause ABH rules and the
> `cardiorespiratory_warning` class were removed — apnea is classified solely
> from the camera breathing pause. This applies to both the detection service
> and the breathing monitor. The ML apnea *prediction* model (§3.1) is
> unchanged (it is trained on PPG features).

---

## 4. REST API Contract

### Read-Only Endpoints (GET)

All GET endpoints are strictly read-only — they **never** trigger actuator state changes.

| Endpoint | Description |
|:---------|:------------|
| `GET /api/patients` | Patient list with vitals, history, ML predictions, and system status |
| `GET /api/system/status` | Consolidated status of all subsystems |
| `GET /api/patients/{id}/apnea-detection/status` | Latest detection result |
| `GET /api/patients/{id}/predictions/latest` | Latest stored ML predictions |
| `GET /api/health` | Backend health check |
| `GET /api/events` | Historical system events from InfluxDB |
| `GET /api/demo/status` | Committee demo status: enabled, active, current context (ungated) |

### Action Endpoints (POST)

| Endpoint | Description |
|:---------|:------------|
| `POST /api/patients/{id}/predictions/run` | Trigger new ML prediction run |
| `POST /api/patients/{id}/apnea-detection/live` | Process a live sensor sample |
| `POST /api/prevention/enable` | Enable prevention system |
| `POST /api/prevention/disable` | Disable prevention system |
| `POST /api/prevention/acknowledge` | Acknowledge emergency stop |
| `POST /api/simulation/trigger-apnea` | Simulate apnea (dev only) |
| `POST /api/simulation/trigger-sepsis` | Simulate sepsis score (dev only) |
| `POST /api/simulation/trigger-temp` | Simulate temperature (dev only) |
| `POST /api/simulation/trigger-humidity` | Simulate humidity (dev only) |
| `POST /api/simulation/reset` | Reset all simulation overrides |
| `POST /api/demo/seed/stable` | Seed s1 baseline demo + activate context (gated, 403 otherwise) |
| `POST /api/demo/seed/apnea` | Seed s2 apnea demo + activate context (gated) |
| `POST /api/demo/seed/sepsis` | Seed s3 sepsis demo + activate context (gated) |
| `POST /api/demo/reset` | Clear the active demo context (gated) |

> Demo seed/reset endpoints require `ENABLE_SCENARIO_TESTING=true` or
> `DEMO_MODE_ENABLED=true`; they never call the prevention manager or actuators. See
> [`committee_demo_mode.md`](committee_demo_mode.md).

---

## 5. Frontend Dashboard Components

| Component | Purpose |
|:----------|:--------|
| `Dashboard.tsx` | Patient list overview with alarm status badges |
| `PatientDetail.tsx` | Full patient detail page — hosts all sub-panels |
| `DetectionPanel.tsx` | Live rule-based apnea detection classification and severity |
| `PreventionPanel.tsx` | SVS/Rescue vibration state, timers, and manual controls |
| `HumidityPanel.tsx` | Humidity readings and humidifier relay status |
| `ThermalPanel` | Heater/fan hysteresis status in PatientDetail |
| `EventLog` | Searchable table of historical system events |
| `SimulationPanel` | Developer controls for injecting test overrides |
| `DemoPanel` | Committee Demo Mode: seed s1/s2/s3 timelines, show active context, reset |

---

## 6. Verification Status

| Category | Count | Status |
|:---------|:-----:|:------:|
| Backend unit tests | 165 | ✅ All passed |
| Frontend TypeScript build | — | ✅ No errors |
| GET endpoint read-only compliance | — | ✅ Verified |
| No fake default sensor values | — | ✅ Returns null |
| Detection → Rescue vibration link | — | ✅ Connected |
| Detection events → InfluxDB | — | ✅ Persisted |
| ML predictions run on schedule | — | ✅ Direct inference |
