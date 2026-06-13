# NeoGuard Integration Audit & Architecture Freeze

Documenting the current system architecture, directories, InfluxDB schema, model parameters, and frontend interfaces prior to making integration edits.

---

## 1. Directory Structures Found

```text
software/
├── neoguard-nicu-monitor (updated) (last)/
│   ├── api_server.py                # Old Flask API server (to remain untouched)
│   ├── sensor_writer_influx.py      # Pi script writing 'sensor_data' & 'incubator' to InfluxDB
│   ├── read_sensors_backend_format.py
│   ├── data_writer.py               # Local simulator writing 'physiological_vitals' and 'incubator_environment'
│   ├── App.tsx                      # Main dashboard React app
│   ├── components/                  # Dashboard, PatientDetail, Login, VitalCard React components
│   ├── services/
│   │   └── api.ts                   # Frontend API integration service
│   └── package.json                 # Node metadata and dependencies
│
└── Apnea Codes/
    ├── APNEA/
    │   ├── real_time_apnea_predictor.py
    │   └── best_model2_complete_case.pkl    # Trained model binary for Apnea Risk classification
    │
    └── SEPSIS/
        ├── real_time_sepsis_risk_predictor.py
        └── best_sepsis_risk_regressor.pkl   # Trained model binary for Sepsis Risk regression
```

---

## 2. InfluxDB Measurement Audit

Two distinct sets of measurements are currently present in the codebase:

### Simulated / Test Data Measurements (from `data_writer.py` / `db_init_jana.py`):
1. **`physiological_vitals`**
   - Tags: `patient_id` (e.g. `baby_01`), `incubator_id` (e.g. `incubator_01`)
   - Fields: `heart_rate` (int), `spo2` (int), `respiration_rate` (int), `skin_temp` (float)
2. **`incubator_environment`**
   - Tags: `incubator_id`
   - Fields: `air_temp` (float), `humidity` (float)

### Physical Pi Sensor Measurements (from `sensor_writer_influx.py`):
1. **`sensor_data`**
   - Tags: `sensor_id`, `patient_id` (e.g. `baby_001`)
   - Fields: `sensor_type` ("Heart Rate", "SpO2", "Temperature"), `reading` (float), `unit` ("bpm", "%", "°C"), `sensor_state` ("Active", "Stabilizing", "Error")
2. **`incubator`**
   - Tags: `incubator_id` (e.g. `inc_A`)
   - Fields: `temperature` (float), `humidity` (float), `status` ("Active"), `patient_id`, `user_id`

### System Controls Event Logging:
1. **`system_events`**
   - Tags: `patient_id` (e.g. `baby_01`), `event_type` (e.g. `VIBRATOR_ON`, `HEATER_OFF`), `severity` (`Normal`, `Warning`, `High`, `Critical`)
   - Fields: `message` (string), `details_json` (stringified JSON dict containing triggers/parameters)

### Integration Boundaries & Normalization Schema:
To be robust against *both* inputs, the backend InfluxDB read layer (`backend/db/influx_client.py`) will automatically support and query **both** schemas. It will output a unified, normalized JSON dictionary for the frontend and feature engineering pipelines:
```json
{
  "patient_id": "baby_01",
  "timestamp": "2026-05-24T...",
  "heart_rate": 142.0,
  "spo2": 97.0,
  "respiration_rate": 45.0,
  "skin_temp": 36.8,
  "air_temp": 34.0,
  "humidity": 60.0
}
```

---

## 3. ML Model Feature Constraints

### 3.1. Apnea Model (`best_model2_complete_case.pkl`)
- **Required Time Window**: 7.5 minutes (~90 samples at 5s write interval).
- **Consumed Features**: Engineered window statistics (mean, std, min, max) of `heart_rate`, `respiration_rate`, `spo2`, `rri` (HRV), `ibi` (breathing peaks), Bradycardia counts/durations, and breathing pause occurrences.
- **Formulas/Approximations**:
  - `mean_rri = 60000 / mean_hr`
  - `mean_ibi = 60 / mean_rr`
- **Output**: Binary classification (`pre_apnea` vs `inter_apnea`), probability, risk level (`Low`, `Medium`, `High`), and suggested action guidelines.

### 3.2. Sepsis Model (`best_sepsis_risk_regressor.pkl`)
- **Required Time Window**: 360 minutes (6 hours).
- **Consumed Features**: Shared physiological window statistics, along with sepsis-specific rolling burdens over 6 hours (`apnea_event_count_6h`, `brady_burden_6h`, `desat_burden_6h`, `hrv_baseline`).
- **Output**: Continuous score (0.0 to 1.0), risk percentage (0% to 100%), clinical risk category (`Low`, `Moderate`, `High`, `Critical`), clinical recommendation text, and list of threshold violation contributors.

---

## 4. Frontend Integration Boundary

- **Compatibility Endpoint**: `GET /api/patients` must retain its current schema to prevent dashboard UI breaks:
  ```json
  [
    {
      "id": "baby_01",
      "name": "Baby 01",
      "heartRate": 145,
      "spO2": 96,
      ...
      "ml": {
        "apnea": {
          "prediction": "inter_apnea",
          "probability": 0.12,
          "status": "Low Risk"
        },
        "sepsis": {
          "score": 0.18,
          "percentage": 18.0,
          "risk_level": "Low"
        }
      }
    }
  ]
  ```
- **New Actions & Interfaces Added**:
  1. **New API Control Endpoints**:
     - `GET /api/system/status`: Exposes consolidated statuses of the state machine, thermal hysteresis loop, and humidity monitor.
     - `POST /api/prevention/enable`: Enables the automated vibration prevention system.
     - `POST /api/prevention/disable`: Manually disables/forces override of the prevention loop.
     - `POST /api/prevention/acknowledge`: Resets the system state from `EMERGENCY_STOPPED` back to `IDLE` after caregiver review.
     - `GET /api/events`: Retreives historical transition events from InfluxDB.
     - `POST /api/simulation/trigger-apnea` / `trigger-sepsis` / `trigger-temp` / `trigger-humidity` / `reset`: Active simulation endpoints used to feed overrides into the running loop.
  2. **Subcomponents in `PatientDetail.tsx`**:
     - `ConfirmedApneaBanner`: Warning card for `EMERGENCY_STOPPED` state with acknowledgment triggers.
     - `PreventionPanel`: Live countdown timers and manual control overrides.
     - `ThermalPanel`: Hysteresis controller status for Heater/Fan outputs and post-run cooldown cycles.
     - `EventLog`: Table to search/filter system state logs.
     - `SimulationPanel`: Controls to inject test vitals/env parameters.

---

## 5. Development Toolchain Verification

- **Python Environment**: Python 3.12.7 (Conda environment `jana`)
- **Node.js Environment**: Node v24.16.0, npm v11.13.0
- **Database Status**: Local InfluxDB instance at `http://localhost:8086/health` is fully reachable, healthy, and operational.
- **Verification Result**: 121/121 backend unit tests passing; frontend builds successfully under Vite.
