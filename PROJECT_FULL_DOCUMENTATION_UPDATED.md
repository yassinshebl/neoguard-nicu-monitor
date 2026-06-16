# Cognitive Incubator Graduation Project — Updated Full Documentation

> **Document Version**: Updated — June 2026  
> **Repository**: `Cognitive-Incubator`  
> **Project Name**: NeoGuard — Neonatal ICU Cognitive Incubator Decision-Support System

> [!IMPORTANT]
> **Clinical MVP Disclaimer**: This software is an MVP proof-of-concept designed for academic research and graduation demonstration. It does **NOT** provide clinically confirmed diagnoses of neonatal apnea or sepsis. All modules are designed as prototypes. Clinical deployment requires proper regulatory approval, validation on larger patient populations, and medical professional oversight.

---

## 1. Project Overview

### 1.1 Problem Being Solved

Preterm infants in the Neonatal Intensive Care Unit (NICU) are highly vulnerable to life-threatening conditions, primarily:

- **Apnea of Prematurity (AOP)**: Cessation of breathing for ≥ 20 seconds, or shorter pauses accompanied by bradycardia (HR < 100 bpm) or oxygen desaturation (SpO₂ < 88%). AOP affects up to 85% of infants born before 34 weeks of gestation.
- **Late-Onset Sepsis (LOS)**: Systemic infection presenting as physiological deterioration — hypothermia, tachycardia, tachypnea, and HRV depression — which can progress to septic shock within hours if undetected.

Current NICU monitoring relies on alarms triggered only *after* critical thresholds are breached, providing limited time for clinical intervention. A system that can **predict** deterioration *before* events occur, while also **detecting** events in real time, would significantly improve neonatal outcomes.

### 1.2 Main Objective

Design and implement a **cognitive neonatal incubator system** that:

1. Continuously monitors the infant's vital signs (heart rate, SpO₂, temperature) and incubator environment (air temperature, humidity) using physical sensors on a Raspberry Pi.
2. Writes all telemetry to a time-series database (InfluxDB) for real-time and historical analysis.
3. Runs **rule-based apnea detection** (real-time, every 3 seconds) to classify the infant's current respiratory state and trigger rescue vibration if confirmed apnea is detected.
4. Runs **ML-based apnea prediction** (every 60 seconds) using a trained XGBoost classifier to estimate future apnea risk and trigger preventive SVS mattress vibration.
5. Runs **ML-based sepsis/deterioration scoring** (every 300 seconds) using a Ridge Regression model to estimate systemic physiological deterioration.
6. Controls physical actuators — heater, fan, humidifier, buzzer (via GPIO), and vibration motors (via Arduino serial) — based on automated decision logic.
7. Presents all data, alerts, and predictions on a web-based **React dashboard** deployed on a server.

### 1.3 Final System Modules

| Module | Purpose |
|:-------|:--------|
| **Sensor Telemetry** | SHT31 (temperature/humidity) + MAX30102 (HR/SpO₂) via I2C on Raspberry Pi |
| **InfluxDB Pipeline** | Time-series storage of all vitals, environment, predictions, and events |
| **Rule-Based Apnea Detection** | Real-time classification into 5 severity levels using clinical thresholds |
| **ML Apnea Prediction** | XGBoost binary classifier predicting pre-apnea risk on 7.5-minute windows |
| **ML Sepsis Scoring** | Ridge Regression estimating continuous physiological deterioration (0–100%) |
| **SVS Vibration Control** | Arduino Uno driving 5× DRV2605L haptic motors for prevention and rescue |
| **Thermal Control** | Hysteresis heater/fan control via GPIO with safety buzzer |
| **Humidity Control** | Hysteresis humidifier relay control via GPIO |
| **FastAPI Backend** | REST API server with background control loop, ML inference, and event logging |
| **React Dashboard** | Web-based patient monitoring interface deployed on server |

### 1.4 What Makes the System "Cognitive"

The system is "cognitive" because it goes beyond simple threshold-based alarms by combining:

- **Predictive intelligence**: ML models that anticipate apnea events and systemic deterioration before they happen, enabling preventive intervention.
- **Dual-layer apnea handling**: Rule-based detection for immediate response (rescue vibration) + ML prediction for early warning (preventive SVS stimulation).
- **Closed-loop actuation**: Predictions and detections directly drive physical actuators (vibration motors, heater, fan, humidifier) without human intervention.
- **Continuous learning potential**: The architecture supports model updates and threshold tuning through a centralized configuration system.

---

## 2. Final System Architecture

### 2.1 Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│                      BABY INSIDE INCUBATOR                              │
│   ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────────┐   │
│   │ MAX30102 │  │  SHT31   │  │  Heater  │  │ SVS Vibration Motors │   │
│   │ HR/SpO₂  │  │Temp/Hum  │  │ Fan/Buzz │  │ (DRV2605L × 5)      │   │
│   └────┬─────┘  └────┬─────┘  └────┬─────┘  └─────────┬────────────┘   │
│        │I2C          │I2C       GPIO│BCM          USB Serial            │
└────────┼─────────────┼──────────────┼──────────────────┼────────────────┘
         │             │              │                  │
    ┌────▼─────────────▼──────────────▼──────────────────▼────────────────┐
    │                    RASPBERRY PI (Edge Node)                         │
    │                                                                     │
    │  ┌────────────────────────┐   ┌──────────────────────────────────┐  │
    │  │ sensor_writer_influx.py│   │   FastAPI Backend + Control Loop │  │
    │  │ • Read SHT31 + MAX30102│   │   • Rule-based apnea detection  │  │
    │  │ • Write to InfluxDB    │   │   • ML apnea prediction (60s)   │  │
    │  │ • Forward to backend   │   │   • ML sepsis prediction (300s) │  │
    │  └────────┬───────────────┘   │   • Thermal hysteresis control  │  │
    │           │HTTP Write         │   • Humidity hysteresis control  │  │
    │           │                   │   • SVS state machine            │  │
    │           ▼                   │   • Event logging to InfluxDB   │  │
    │  ┌────────────────────────┐   └──────┬──────────┬──────────┬─────┘  │
    │  │     InfluxDB v2        │◄─────────┘ GPIO Out │  Serial  │       │
    │  │  (Server / Local)      │                     │          │       │
    │  └────────────────────────┘              ┌──────▼─────┐ ┌──▼────┐  │
    │                                          │Heater/Fan/ │ │Arduino│  │
    │                                          │Humidifier/ │ │ Uno   │  │
    │                                          │Buzzer      │ │DRV2605│  │
    │                                          └────────────┘ └───────┘  │
    └─────────────────────────────────────────────────────────────────────┘
                                    │
                              HTTP API │
                                    ▼
    ┌─────────────────────────────────────────────────────────────────────┐
    │                    SERVER (DigitalOcean)                             │
    │                                                                     │
    │  ┌────────────────┐  ┌──────────────────┐  ┌────────────────────┐  │
    │  │   InfluxDB v2   │  │  FastAPI Backend  │  │  React Dashboard   │  │
    │  │ influxdb.       │  │  neoguard.        │  │  (Vite static)     │  │
    │  │ <SERVER_DOMAIN> │  │  <SERVER_DOMAIN>  │  │  Served by Nginx   │  │
    │  └────────────────┘  └──────────────────┘  └────────────────────┘  │
    └─────────────────────────────────────────────────────────────────────┘
                                    │
                              HTTPS │
                                    ▼
    ┌─────────────────────────────────────────────────────────────────────┐
    │          CLIENT (PC / Tablet / Mobile Browser)                       │
    │  ┌───────────────────────────────────────────────────────────────┐  │
    │  │  NeoGuard Dashboard                                           │  │
    │  │  • Patient list with alarm badges                             │  │
    │  │  • Real-time vitals cards (HR, SpO₂, Temp, RR)               │  │
    │  │  • Apnea detection panel (5 states + reasons)                 │  │
    │  │  • SVS/Rescue prevention panel (state machine status)         │  │
    │  │  • Thermal panel (heater/fan hysteresis status)               │  │
    │  │  • Humidity panel (humidifier relay status)                    │  │
    │  │  • ML predictions (apnea risk %, sepsis deterioration %)      │  │
    │  │  • Event history log                                          │  │
    │  │  • Developer simulation controls                              │  │
    │  └───────────────────────────────────────────────────────────────┘  │
    └─────────────────────────────────────────────────────────────────────┘
```

### 2.2 Architectural Layers

| Layer | Components | Location |
|:------|:-----------|:---------|
| **Sensor Layer** | SHT31 (I2C 0x44), MAX30102 (I2C 0x57) | Incubator hardware |
| **Edge Processing** | `sensor_writer_influx.py`, FastAPI backend | Raspberry Pi |
| **Actuation Layer** | Heater (GPIO 12), Fan (GPIO 17), Humidifier (GPIO 27), Buzzer (GPIO 23), Arduino DRV2605L × 5 | Raspberry Pi + Arduino Uno |
| **Database Layer** | InfluxDB v2 (`sensor_data` bucket) | Server (or local Pi) |
| **ML/Intelligence Layer** | Rule-based detection v3, XGBoost apnea prediction, Ridge sepsis regression | FastAPI backend |
| **Frontend Layer** | React + Vite + TypeScript dashboard | Server (Nginx static) |

---

## 3. Repository Structure

The repository contains **four main folders** plus root-level scripts and documentation:

```
Cognitive-Incubator/
│
├── Apnea Codes/                     # ML pipeline training & research
│   ├── APNEA/                       # Apnea prediction models & pipelines
│   ├── SEPSIS/                      # Sepsis risk regression models & pipelines
│   ├── requirements.txt             # Python dependencies for ML training
│   ├── PROJECT_FULL_DOCUMENTATION.md # Previous full project documentation
│   └── visualize_signals.ipynb      # Raw signal visualization notebook
│
├── apnea_detection_extracted/       # Rule-based apnea detection documentation
│   ├── apnea_detection_documentation.md  # v3 rule-based detection spec
│   ├── apnea_detection_pipeline.py  # ML detection training pipeline (research)
│   └── best_apnea_detection_model.pkl # ML detection model (research only)
│
├── arduino/                         # Arduino vibration controller firmware
│   └── vibration_controller/
│       └── vibration_controller.ino  # DRV2605L motor control firmware
│
├── neoguard-nicu-monitor (updated) (last)/  # Main application (backend + frontend)
│   ├── backend/                     # FastAPI server, control loop, ML services
│   ├── frontend/                    # React + Vite dashboard
│   ├── docs/                        # Deployment and architecture guides
│   ├── sensor_writer_influx.py      # Final Pi sensor → InfluxDB writer
│   ├── data_writer.py               # PC data simulator
│   ├── read_sensors_backend_format.py # Early sensor test script
│   ├── db_init_jana.py              # InfluxDB schema initialization
│   ├── sim.py                       # Vital signs simulation generator
│   ├── .env.example.pi              # Pi environment variable template
│   ├── requirements.txt             # Backend Python dependencies
│   ├── requirements_pi.txt          # Pi-specific hardware dependencies
│   └── metadata.json                # Project metadata
│
├── sht31_max30102_influx (1).py     # Earlier version of sensor writer (root)
├── system_logic.md                  # Backend system logic documentation (Phases 1–3)
└── .gitignore
```

### 3.1 Folder Purposes

| Folder | Purpose | Status |
|:-------|:--------|:-------|
| `Apnea Codes/` | ML pipeline training code for apnea prediction (XGBoost) and sepsis risk regression (Ridge). Contains datasets, trained model `.pkl` files, performance analysis, and documentation. | **Research/Training — not deployed on Pi** |
| `apnea_detection_extracted/` | Documentation and research files for the rule-based apnea detection system (v3). Contains the detection specification, an ML-based detection training pipeline (retained for research comparison), and an older ML detection model. | **Documentation + Research archive** |
| `arduino/` | Arduino Uno firmware for controlling 5× DRV2605L haptic vibration motors via a TCA9548A I2C multiplexer. Receives serial commands from the Raspberry Pi. | **Final firmware — deployed on Arduino** |
| `neoguard-nicu-monitor (updated) (last)/` | The main application folder containing the FastAPI backend, React frontend, sensor writer scripts, database initialization, deployment guides, and all production code. | **Final application — deployed on Pi + Server** |

### 3.2 Important Files Reference Table

| File Path | Type | Purpose |
|:----------|:-----|:--------|
| `neoguard-nicu-monitor (updated) (last)/sensor_writer_influx.py` | Final service script | Reads SHT31 + MAX30102 via I2C, writes to InfluxDB, optionally forwards to backend |
| `neoguard-nicu-monitor (updated) (last)/backend/main.py` | Final service script | FastAPI application entry point with lifespan background control loop |
| `neoguard-nicu-monitor (updated) (last)/backend/control/system_loop.py` | Final service script | Background control loop (3s interval): detection, prediction, thermal, humidity |
| `neoguard-nicu-monitor (updated) (last)/backend/ml/apnea_detection_service.py` | Final service | Rule-based apnea detection v3 engine |
| `neoguard-nicu-monitor (updated) (last)/backend/ml/apnea_service.py` | Final service | ML apnea prediction service (loads XGBoost model) |
| `neoguard-nicu-monitor (updated) (last)/backend/ml/sepsis_service.py` | Final service | ML sepsis risk prediction service (loads Ridge model) |
| `neoguard-nicu-monitor (updated) (last)/backend/control/apnea_prevention.py` | Final service | SVS + Rescue vibration state machine |
| `neoguard-nicu-monitor (updated) (last)/backend/control/thermal_controller.py` | Final service | Heater/fan hysteresis controller |
| `neoguard-nicu-monitor (updated) (last)/backend/control/humidity_monitor.py` | Final service | Humidifier hysteresis controller |
| `neoguard-nicu-monitor (updated) (last)/backend/actuators/driver.py` | Final service | Hardware Abstraction Layer (GPIO / Simulation) |
| `neoguard-nicu-monitor (updated) (last)/backend/actuators/arduino_vibration_client.py` | Final service | Serial USB client for Arduino vibration motors |
| `neoguard-nicu-monitor (updated) (last)/backend/db/influx_client.py` | Final service | InfluxDB read/write client |
| `neoguard-nicu-monitor (updated) (last)/backend/db/event_logger.py` | Final service | System event persistence to InfluxDB |
| `neoguard-nicu-monitor (updated) (last)/backend/neoguard_config.py` | Configuration | Central configuration singleton (all thresholds, GPIO pins, timing) |
| `neoguard-nicu-monitor (updated) (last)/frontend/App.tsx` | Final frontend | React application root with polling and patient navigation |
| `neoguard-nicu-monitor (updated) (last)/data_writer.py` | Simulator | PC-side data simulation writer for development |
| `neoguard-nicu-monitor (updated) (last)/read_sensors_backend_format.py` | Test/helper | Early sensor test script using Adafruit libraries and smbus2 |
| `neoguard-nicu-monitor (updated) (last)/db_init_jana.py` | Setup/helper | InfluxDB schema initialization seed script |
| `sht31_max30102_influx (1).py` | Earlier version | Earlier standalone sensor writer (superseded by the one inside `neoguard-nicu-monitor`) |
| `Apnea Codes/APNEA/ml_pipeline.py` | Training script | Apnea classification training pipeline |
| `Apnea Codes/APNEA/real_time_apnea_predictor.py` | Demo/simulator | Standalone apnea prediction simulator |
| `Apnea Codes/APNEA/app.py` | Standalone API | Standalone FastAPI apnea prediction API (not used in final integration) |
| `Apnea Codes/SEPSIS/sepsis_risk_pipeline.py` | Training script | Sepsis feature engineering and regression training pipeline |
| `arduino/vibration_controller/vibration_controller.ino` | Final firmware | Arduino DRV2605L motor control firmware |

---

## 4. Raspberry Pi Implementation

This is the core edge-computing layer of the system. The Raspberry Pi connects to physical sensors via I2C, runs the sensor telemetry writer, hosts the FastAPI backend with the control loop, and drives GPIO actuators.

### 4.1 Script Summary Table

| Script | Purpose | Hardware Used | Inputs | Outputs | InfluxDB? | Type |
|:-------|:--------|:-------------|:-------|:--------|:----------|:-----|
| `neoguard-nicu-monitor (updated) (last)/sensor_writer_influx.py` | Read sensors, write telemetry to InfluxDB, optionally forward to backend | MAX30102 (I2C 0x57), SHT31 (I2C 0x44/0x45) | I2C bus readings, CLI args, `.env` | InfluxDB points, console log, HTTP POST to backend | **Yes** — `physiological_vitals`, `incubator_environment`, `system_status` | Final service |
| `neoguard-nicu-monitor (updated) (last)/backend/main.py` | Start FastAPI server + background control loop | GPIO pins (12, 17, 27, 23), Arduino USB serial | InfluxDB queries, sensor data | REST API responses, GPIO commands, serial commands | **Yes** — reads and writes | Final service |
| `neoguard-nicu-monitor (updated) (last)/read_sensors_backend_format.py` | Test sensor reading with Adafruit libraries | MAX30102 (I2C bus 1), SHT31 (default I2C) | I2C bus 1 readings | Console output in backend format | **No** | Test/helper |
| `sht31_max30102_influx (1).py` | Earlier standalone sensor writer | MAX30102, SHT31 (I2C bus 3) | I2C bus 3, CLI args | InfluxDB points | **Yes** | Earlier version |

### 4.2 Detailed Script Analysis

#### 4.2.1 `sensor_writer_influx.py` (Final Sensor Telemetry Service)

**Path**: `neoguard-nicu-monitor (updated) (last)/sensor_writer_influx.py`

This is the **primary sensor telemetry script** that runs continuously on the Raspberry Pi. It serves as the data acquisition layer for the entire system.

**Architecture**:
- **`SensorReader` class**: Runs a background thread that continuously samples the MAX30102 at ~100 Hz for PPG beat detection and reads the SHT31 once per second for temperature/humidity. Thread-safe access to the latest readings via a lock.
- **`InfluxWriter` class**: Builds and writes InfluxDB data points for three measurements. Performs health checks and handles write failures gracefully.
- **`post_live_apnea_detection()` function**: Optionally forwards live PPG readings (HR, SpO₂) to the backend's apnea detection API endpoint via HTTP POST in a separate thread.
- **Main loop**: Reads sensor data at a configurable interval (default 1 second), writes to InfluxDB, and optionally forwards to the backend.

**Sensor Initialization**:
- **MAX30102**: Initialized via `qwiic_max3010x` SparkFun library on a configurable I2C bus (default bus 3, physical pins 16/18). Configured with `powerLevel=0x1F`, `sampleAverage=4`, `ledMode=2` (Red + IR), `sampleRate=100`, `pulseWidth=411`, `adcRange=4096`.
- **SHT31**: Initialized via `smbus2` on the same I2C bus. Probes addresses 0x44 and 0x45. Reads temperature/humidity with CRC-8 verification (polynomial 0x31).

**Heart Rate Calculation**:
- Simple peak detection on the IR signal buffer (100 samples). A beat is registered when the signal rises above the running average and then falls, with a minimum 0.35-second refractory period. HR is calculated from the average of the last 8 inter-beat intervals. Values outside 40–220 bpm are rejected.

**SpO₂ Calculation**:
- Ratio-of-ratios method: `R = (RED_AC / RED_DC) / (IR_AC / IR_DC)`, then `SpO₂ = 110.0 - 25.0 × R`, clamped to 70–100%. Requires at least 50 samples. This is a prototype estimation, not clinically calibrated.

**CLI Arguments**:
- `--patient-id` (default: `baby_001` or `PATIENT_ID` env var)
- `--incubator-id` (default: `incubator_01` or `INCUBATOR_ID` env var)
- `--i2c-bus` (default: `3` or `I2C_BUS` env var)
- `--write-interval` (default: `1.0` seconds)
- `--influx-url`, `--influx-org`, `--influx-bucket`, `--influx-token` (from env or CLI)
- `--backend-url` (for live apnea detection forwarding)
- `--enable-apnea-detection-call` (flag to enable live forwarding)
- `--insecure` (disable SSL verification)

**InfluxDB Points Written**:

1. **`physiological_vitals`**: Tags: `patient_id`, `incubator_id`, `source`. Fields: `heart_rate` (int), `spo2` (int), `skin_temp` (float), `ir_raw` (int), `red_raw` (int). Only non-None fields are written.
2. **`incubator_environment`**: Tags: `incubator_id`, `source`. Fields: `air_temp` (float), `humidity` (float).
3. **`system_status`**: Tags: `incubator_id`. Fields: `ppg_status`, `temperature_sensor_status`, `database_status`, `hardware_mode`.

#### 4.2.2 `read_sensors_backend_format.py` (Test/Helper Script)

**Path**: `neoguard-nicu-monitor (updated) (last)/read_sensors_backend_format.py`

This is an **earlier test script** that reads sensors using the Adafruit CircuitPython library for SHT31 and a custom smbus2-based MAX30102 driver on I2C bus 1 (default Pi pins 3/5). It does **not** write to InfluxDB; it prints readings to the console in the backend's expected format (`sensor_data` measurement schema). It includes signal quality checks such as:
- Minimum signal range (< 2000 = weak/no finger)
- Mean IR range validation (30000–220000)
- Jump rejection (HR change > 25 bpm or SpO₂ change > 5% between readings)
- Stabilization period (3 readings after finger contact change)
- Error count smoothing (up to 3 consecutive errors use last valid value)

This script served as an integration testing tool during development and is **not part of the final deployment**.

#### 4.2.3 `sht31_max30102_influx (1).py` (Root-Level Earlier Version)

**Path**: `Cognitive-Incubator/sht31_max30102_influx (1).py`

This is an **earlier version** of the sensor writer script, functionally identical in sensor logic to the final `sensor_writer_influx.py` but without the live apnea detection forwarding feature and `.env` file support. It is retained in the repository for reference. The final version inside `neoguard-nicu-monitor (updated) (last)/` supersedes it.

---

## 5. Sensor Modules

### 5.1 MAX30102 — Pulse Oximeter / Heart Rate Sensor

| Property | Value |
|:---------|:------|
| **Measures** | Heart rate (bpm) via PPG peak detection; SpO₂ (%) via ratio-of-ratios |
| **I2C Address** | `0x57` |
| **I2C Bus** | Configurable (default bus 3: GPIO23/GPIO24, pins 16/18) |
| **Clinical Need** | Continuous cardiac monitoring and oxygen saturation tracking. Bradycardia (HR < 100 bpm) and desaturation (SpO₂ < 88%) are key indicators of neonatal apnea and sepsis. |
| **Script** | `sensor_writer_influx.py` → `SensorReader._init_max30102()` |
| **Library** | `sparkfun-qwiic-max3010x`, `sparkfun-qwiic-i2c` |
| **Sample Rate** | 100 Hz (IR + Red LEDs) |
| **Data Quality** | Values outside 40–220 bpm (HR) or 70–100% (SpO₂) are rejected. Beat detection uses a refractory period of 0.35 seconds. SpO₂ requires ≥ 50 samples. Signals with IR/Red < 1000 are ignored (no finger). |
| **Output Fields** | `heart_rate` (int), `spo2` (int), `ir_raw` (int), `red_raw` (int) |

### 5.2 SHT31 — Temperature and Humidity Sensor

| Property | Value |
|:---------|:------|
| **Measures** | Temperature (°C) and Relative Humidity (%) |
| **I2C Address** | `0x44` (primary) or `0x45` (alternate) — auto-detected |
| **I2C Bus** | Same bus as MAX30102 (default bus 3) |
| **Clinical Need** | Temperature instability (hypothermia < 36.0°C or fever > 38.5°C) is a sensitive indicator of neonatal sepsis. Humidity affects respiratory comfort and skin integrity. |
| **Script** | `sensor_writer_influx.py` → `SensorReader._init_sht31()` and `_read_sht31()` |
| **Library** | `smbus2` |
| **Data Quality** | CRC-8 verification (polynomial 0x31, init 0xFF) on every reading. Failed CRC returns None. High-repeatability measurement mode with clock stretching disabled. |
| **Temperature Formula** | `T = -45.0 + (175.0 × raw / 65535.0)` |
| **Humidity Formula** | `H = 100.0 × raw / 65535.0` |
| **Output Fields** | `skin_temp` / `air_temp` (float), `humidity` (float) |

### 5.3 Respiration Rate

Respiration rate is **not directly measured by a dedicated sensor** in the current implementation. The system handles respiration data through the following mechanisms:

- **Backend system loop**: Uses `respiration_rate` from InfluxDB if available (from the `physiological_vitals` measurement). If RR < 15 breaths/min, a 15-second warning pause is inferred as a proxy.
- **Live apnea detection**: Accepts `time_since_last_breath_sec` and `max_pause_sec` from external sources (camera module or simulated input).
- **Simulation mode**: When `simulated_apnea` is active, an artificial pause counter increments by 3 seconds per loop tick, simulating progressive breathing cessation with corresponding HR/SpO₂ drops.

> **Note**: The apnea detection documentation (`apnea_detection_documentation.md`) references camera-based marker tracking providing `time_since_last_breath_sec` for live pause detection. While this architecture is designed in the detection rules, the camera respiration module's implementation details for real-time streaming are not found as a standalone script in the scanned repository files. The rule-based detection engine is fully implemented and ready to receive camera data when available.

---

## 6. Camera-Based Respiration Monitoring

### 6.1 Design and Architecture

The apnea detection documentation (`apnea_detection_extracted/apnea_detection_documentation.md`) describes a camera-based respiration monitoring approach that provides:

- `time_since_last_breath_sec`: A real-time growing value capturing ongoing breathing pauses as they happen.
- `max_pause_sec`: The longest completed pause within a rolling window.
- `mean_rr`, `min_rr`, `max_rr`: Respiratory rate statistics from breath-by-breath analysis.

The documentation states (dated 2026-06-11): *"Camera marker tracking → breath peak detection → true inter-breath intervals → true `max_pause_sec` + real-time `time_since_last_breath_sec`."*

### 6.2 Integration with Apnea Detection

The `detect_apnea_live()` function in the backend's `apnea_detection_service.py` is designed to accept these camera-derived features. The effective pause value for classification is `max(time_since_last_breath_sec, max_pause_sec)`, enabling detection of both ongoing and completed pauses.

### 6.3 What It Replaced

The ML pipeline documentation (`ml_pipeline_documentation.md`) and the `neoguard_config.py` configuration contain references to a `RADAR_SETTLING_DELAY_SEC` parameter, suggesting that radar-based respiration monitoring was part of an earlier design plan. The current documentation and detection system architecture are built around camera-based marker tracking rather than radar.

### 6.4 Current Status

The rule-based detection engine and the backend system loop are fully implemented to receive and process camera respiration data. The detection API endpoint (`POST /api/patients/{id}/apnea-detection/live`) accepts all required camera features. In the absence of live camera data, the system falls back to RR-based proxy estimation and simulation controls.

---

## 7. InfluxDB Data Pipeline

### 7.1 Database Configuration

| Parameter | Value |
|:----------|:------|
| **Database** | InfluxDB v2 |
| **Organization** | `NeoGuard` |
| **Bucket** | `sensor_data` |
| **Server** | Deployed on DigitalOcean server behind Nginx reverse proxy (HTTPS) |
| **Also Available** | Can run locally on Pi or development PC |

> [!IMPORTANT]
> All InfluxDB URLs, tokens, and credentials in the codebase should be treated as sensitive. This documentation uses placeholders: `<INFLUX_URL>`, `<INFLUX_TOKEN>`, `<INFLUX_ORG>`, `<INFLUX_BUCKET>`.

### 7.2 Scripts That Write to InfluxDB

| Script | Writes To | Source |
|:-------|:----------|:-------|
| `sensor_writer_influx.py` (Pi) | `physiological_vitals`, `incubator_environment`, `system_status` | Real I2C sensors |
| `data_writer.py` (PC simulator) | `physiological_vitals`, `incubator_environment` | Simulated random values |
| `backend/control/system_loop.py` | `apnea_detection_events`, `system_events`, `apnea_predictions`, `sepsis_predictions` | Rule engine + ML models |
| `backend/db/event_logger.py` | `system_events` | State transitions, temperature/humidity changes, detection events |
| `backend/routes/predictions.py` | `apnea_predictions`, `sepsis_predictions` | ML prediction results |
| `db_init_jana.py` | Multiple measurements (seed data) | Static initialization values |

### 7.3 Measurement Schema

#### Physiological Data

| Measurement | Tags | Fields | Source |
|:------------|:-----|:-------|:-------|
| `physiological_vitals` | `patient_id`, `incubator_id`, `source` | `heart_rate` (int), `spo2` (int), `respiration_rate` (int), `skin_temp` (float), `ir_raw` (int), `red_raw` (int) | Pi sensors / PC simulator |
| `incubator_environment` | `incubator_id`, `source` | `air_temp` (float), `humidity` (float) | SHT31 / simulator |
| `system_status` | `incubator_id` | `ppg_status`, `temperature_sensor_status`, `database_status`, `hardware_mode` | Sensor writer |

#### ML Predictions

| Measurement | Tags | Fields |
|:------------|:-----|:-------|
| `apnea_predictions` | `patient_id`, `model_name`, `model_version` | `prediction`, `probability`, `status`, `threshold_used`, `feature_quality_json` |
| `sepsis_predictions` | `patient_id`, `model_name`, `model_version` | `score`, `percentage`, `risk_level`, `recommendation`, `contributors_json`, `feature_quality_json` |

#### Detection & Events

| Measurement | Tags | Fields |
|:------------|:-----|:-------|
| `apnea_detection_events` | `patient_id`, `detection_class`, `severity` | `confirmed_apnea`, `critical_event`, `rescue_action_requested`, `is_actionable`, `max_pause_sec`, `min_hr`, `min_spo2`, `reasons_json`, `recommended_action` |
| `system_events` | `patient_id`, `event_type`, `severity` | `message`, `details_json` |

### 7.4 Patient ID Handling

The patient ID is configured via:
- `PATIENT_ID` environment variable (default `baby_01` for backend, `baby_001` for sensor writer)
- `--patient-id` CLI argument for `sensor_writer_influx.py`

All InfluxDB writes and queries use this tag to associate data with specific patients. The backend queries patient data using `config.PATIENT_ID` from the centralized configuration.

### 7.5 Data Flow: Pi → InfluxDB → Dashboard

1. `sensor_writer_influx.py` reads sensors and writes to `<INFLUX_URL>` using `<INFLUX_TOKEN>`.
2. The backend's `influx_client.py` queries `physiological_vitals` and `incubator_environment` to get latest sensor values.
3. The system loop processes readings and writes detection events and predictions back to InfluxDB.
4. The frontend polls `GET /api/patients` every 3 seconds, which internally queries InfluxDB for the latest vitals, predictions, and events.
5. The dashboard displays real-time data or falls back to simulated mode if the database is unavailable.

---

## 8. Backend / Server Implementation

### 8.1 Technology Stack

- **Framework**: FastAPI (Python 3.10–3.12)
- **ASGI Server**: Uvicorn
- **Database Client**: `influxdb-client` Python library
- **ML Libraries**: `scikit-learn`, `joblib`, `numpy`
- **Configuration**: `python-dotenv` for `.env` file support

### 8.2 Application Architecture

**Entry Point**: `backend/main.py`

The FastAPI application uses a `lifespan` context manager that:
1. **On startup**: Creates an `asyncio` task running `run_system_control_loop()` in the background.
2. **On shutdown**: Cancels the loop task and calls `driver.shutdown()` and `arduino_client.shutdown()` for safe actuator cleanup.

The app includes CORS middleware configured from the `CORS_ORIGINS` environment variable and registers 10 route modules.

### 8.3 Background Control Loop

**File**: `backend/control/system_loop.py`

The control loop runs every **3 seconds** and executes the following sequence:

1. **Read environment data**: Temperature and humidity from InfluxDB (or simulation overrides).
2. **Read vitals**: Heart rate and SpO₂ from InfluxDB.
3. **Handle breathing pause**: From simulation or RR-based proxy.
4. **Feed breathing monitor**: Process respiratory samples for rolling-window breath analysis.
5. **Run live apnea detection** (`detect_apnea_live()`): Classify current state into 5 severity levels.
6. **Handle rescue vibration**: If detection outputs `rescue_action_requested`, trigger emergency vibration and cancel any active SVS session.
7. **Run scheduled ML predictions**:
   - **Apnea prediction**: Every 60 seconds — runs XGBoost on a 7.5-minute feature window, feeds result into the prevention state machine.
   - **Sepsis prediction**: Every 300 seconds — runs Ridge regression on a 6-hour feature window, logs advisory result.
8. **Run thermal control**: Hysteresis heater/fan logic.
9. **Run humidity control**: Hysteresis humidifier logic.
10. **Log state transitions**: All changes are persisted to InfluxDB via the event logger.

### 8.4 REST API Endpoints

#### Read-Only (GET)

| Endpoint | Description |
|:---------|:------------|
| `GET /api/health` | Backend health check |
| `GET /api/patients` | Patient list with vitals, history, ML predictions, system status |
| `GET /api/system/status` | Consolidated status of all subsystems (prevention, thermal, humidity, detection, actuators) |
| `GET /api/patients/{id}/apnea-detection/status` | Latest apnea detection result |
| `GET /api/patients/{id}/predictions/latest` | Latest stored ML predictions |
| `GET /api/events` | Historical system events from InfluxDB |

#### Action (POST)

| Endpoint | Description |
|:---------|:------------|
| `POST /api/patients/{id}/predictions/run` | Trigger new ML prediction run (apnea and/or sepsis) |
| `POST /api/patients/{id}/apnea-detection/live` | Process a live sensor sample through detection rules |
| `POST /api/prevention/enable` | Enable prevention system |
| `POST /api/prevention/disable` | Disable prevention system |
| `POST /api/prevention/acknowledge` | Acknowledge emergency stop |
| `POST /api/simulation/trigger-apnea` | Simulate apnea (development) |
| `POST /api/simulation/trigger-sepsis` | Simulate sepsis score (development) |
| `POST /api/simulation/trigger-temp` | Simulate temperature (development) |
| `POST /api/simulation/trigger-humidity` | Simulate humidity (development) |
| `POST /api/simulation/reset` | Reset all simulation overrides |

> **Design Rule**: All GET endpoints are strictly read-only — they never trigger actuator state changes. Actuator control is exclusive to the background system loop.

### 8.5 ML Model Loading

**File**: `backend/config.py`

ML model paths are resolved relative to the project structure:
- **Apnea model**: `Apnea Codes/APNEA/best_model2_complete_case.pkl` (XGBoost classifier)
- **Sepsis model**: `Apnea Codes/SEPSIS/best_sepsis_risk_regressor.pkl` (Ridge Regression)

These paths can be overridden via `APNEA_MODEL_PATH` and `SEPSIS_MODEL_PATH` environment variables.

### 8.6 Central Configuration

**File**: `backend/neoguard_config.py`

A `@dataclass`-based singleton (`cfg`) that centralizes all thresholds, timing values, GPIO pins, and operating modes. Every field can be overridden by environment variables. Key configuration groups:

- **Operating Mode**: `SIMULATION_MODE` (default `True`), `GPIO_ENABLED` (default `False`)
- **Arduino Serial**: `ARDUINO_SERIAL_ENABLED`, `ARDUINO_SERIAL_PORT`, `ARDUINO_BAUD_RATE`
- **SVS Prevention**: Session duration (600s), vibration ON/OFF times (10s/20s), cooldown (300s)
- **Rescue Vibration**: Duration (20s)
- **Apnea Risk Thresholds**: Medium ≥ 0.30, High ≥ 0.70
- **Thermal Control**: Heater ON below 36.2°C, OFF above 36.7°C, warning at 37.5°C, critical at 38.0°C
- **Humidity Control**: Humidifier ON below 40%, OFF above 60%, warning at 70%
- **GPIO Pins**: Heater (12), Fan (17), Humidifier (27), Buzzer (23)
- **Prediction Intervals**: Apnea (60s), Sepsis (300s)

A `validate()` method checks for configuration inconsistencies (e.g., inverted thresholds).

---

## 9. Frontend / Dashboard

### 9.1 Technology Stack

- **Framework**: React 18 + TypeScript
- **Build Tool**: Vite
- **Styling**: Tailwind-inspired utility CSS classes
- **Icons**: Lucide React
- **Deployment**: Built statically via `npm run build`, served by Nginx on the server

### 9.2 Dashboard Components

| Component | Purpose |
|:----------|:--------|
| `Dashboard.tsx` | Patient list overview with status badges (Stable/Warning/Emergency) |
| `PatientDetail.tsx` | Full patient detail page hosting all sub-panels |
| `DetectionPanel.tsx` | Live rule-based apnea detection classification and severity (5 states) |
| `PreventionPanel.tsx` | SVS/Rescue vibration state, timers, and manual controls |
| `ThermalPanel.tsx` | Heater/fan hysteresis status and temperature display |
| `HumidityPanel.tsx` | Humidity readings and humidifier relay status |
| `EventLog.tsx` | Searchable table of historical system events |
| `SimulationPanel.tsx` | Developer controls for injecting test overrides |
| `ConfirmedApneaBanner.tsx` | Emergency banner for confirmed apnea events |
| `VitalCard.tsx` | Reusable vital sign display card |
| `Login.tsx` | Role-based login (Doctor/Nurse) |

### 9.3 Data Flow

The frontend polls `GET /api/patients` every **3 seconds** via `fetchAllData()` in `services/api.ts`. If the backend is connected to InfluxDB and returns valid data, the dashboard displays real-time values. If the database is unavailable, the frontend automatically falls back to a local simulation mode that generates random vital fluctuations.

The dashboard displays:
- Connection status indicator (InfluxDB Connected / Simulated Data Mode)
- Emergency alert bar (animated, floating) for critical vitals
- Patient vital cards: HR, SpO₂, Temperature, Respiration Rate
- ML prediction results: Apnea risk percentage and sepsis deterioration score
- Incubator environment: Air temperature and humidity
- System status: Prevention state, thermal state, humidity state, actuator states

### 9.4 Server Deployment

The frontend is deployed on a DigitalOcean server:
- **Dashboard URL**: `https://<SERVER_DOMAIN>`
- **API URL**: `https://<SERVER_DOMAIN>/api`
- Built with `VITE_API_BASE_URL` pointing to the server's API.
- Nginx serves static files from `frontend/dist/` and reverse-proxies `/api/` and `/docs` to the FastAPI backend.

---

## 10. Apnea Detection / Prediction Approach

The system implements a **dual-layer** apnea handling architecture with clearly separated detection and prediction responsibilities.

### 10.1 Rule-Based Apnea Detection (v3) — Real-Time

**File**: `backend/ml/apnea_detection_service.py`  
**Documentation**: `apnea_detection_extracted/apnea_detection_documentation.md`

**Purpose**: Identify apnea events as they are **currently happening** and trigger immediate reactive responses.

**Method**: Stateless clinical threshold rules evaluated every 3 seconds (every system loop tick).

**5 Detection States** (priority order, highest first):

| State | Severity | Trigger Condition |
|:------|:---------|:-----------------|
| `critical_event` | Critical | Pause ≥ 30s, OR HR < 60 bpm, OR SpO₂ < 80% |
| `apnea_event` | High | Pause ≥ 20s, OR (pause 10–20s AND (HR < 100 OR SpO₂ < 88%)) |
| `warning_pause` | Warning | Pause ≥ 10s (without apnea/critical conditions) |
| `cardiorespiratory_warning` | Warning | HR < 100 OR SpO₂ < 88% (without breathing pause) |
| `no_apnea` | Normal | None of the above |

**Key Design Decisions**:
- `critical_event` **always** overrides all other states, even if the pause appears normal — HR < 60 or SpO₂ < 80 alone triggers critical.
- Missing values are handled safely: if SpO₂ is unavailable, SpO₂-based rules are skipped; if HR is unavailable, HR-based rules are skipped; if pause is unavailable, it defaults to 0.
- Every detection result includes human-readable `reasons` (e.g., "Bradycardia warning: HR 92 bpm (<100 bpm)") and `thresholds_triggered` flags for dashboard display.

**Output Fields**: `detection_class`, `severity`, `confirmed_apnea`, `critical_event`, `rescue_action_requested`, `is_actionable`, `reasons`, `key_values`, `recommended_action`, `data_quality`.

**Action**: `critical_event` or `apnea_event` → triggers rescue vibration (single motor, 20 seconds).

### 10.2 ML-Based Apnea Prediction — Early Warning

**Files**: `backend/ml/apnea_service.py`, `Apnea Codes/APNEA/ml_pipeline.py`  
**Model**: `Apnea Codes/APNEA/best_model2_complete_case.pkl`

**Purpose**: Predict future apnea risk **before** an event occurs, enabling preventive SVS mattress vibration.

**Method**: XGBoost binary classifier trained on a semi-synthetic dataset of 10 preterm infants from the PhysioNet Preterm Infant Cardio-Respiratory Signals Database.

| Property | Value |
|:---------|:------|
| **Algorithm** | XGBoost (selected best model) |
| **Training Data** | 2,808 windows × 44 features (36 real + 8 synthetic SpO₂) |
| **Window Size** | 7.5 minutes |
| **Target Classes** | `inter_apnea` (stable, 90.2%) vs. `pre_apnea` (imminent event, 9.8%) |
| **Run Frequency** | Every 60 seconds |
| **Test ROC-AUC** | 0.933 |
| **Test F1** | 0.825 |
| **CV Mean F1** | 0.814 |

**Risk Thresholds** (applied to the predicted probability):

| Probability | Risk Level | SVS Action |
|:------------|:-----------|:-----------|
| < 0.30 | Low | No action |
| 0.30–0.69 | Medium | Start SVS prevention session |
| ≥ 0.70 | High | Start SVS prevention session |

**Action**: Medium or High risk → triggers 10-minute SVS prevention vibration session.

### 10.3 Why the Dual-Layer Architecture

The architecture changed from an ML-only approach to rule-based detection + ML prediction for the following reasons:

1. **Detection needs determinism**: Active apnea detection uses well-established clinical thresholds (pause ≥ 20s, HR < 60, SpO₂ < 80) that are universally recognized. Rule-based classification is transparent, auditable, and does not require retraining.
2. **Detection dataset is severely imbalanced**: 99.0% `no_apnea`, 0.5% `apnea_event`, 0.5% `critical_event` — making ML models prone to over-confidence on the majority class.
3. **Prediction benefits from ML**: Identifying *pre-apnea* windows (subtle physiological patterns preceding events) is a pattern recognition task well-suited to ML, where the feature space includes 44 statistical metrics across cardiac, respiratory, and oxygen domains.
4. **Priority rule**: Detection (what is happening NOW) always overrides prediction (what MIGHT happen). If rescue vibration is triggered by detection, any active SVS prevention session is immediately cancelled.

### 10.4 ML Detection Files (Research Only)

The following files in the repository are ML-based detection models and pipelines retained for research comparison. They are **not used** by the real-time service:

| File | Description |
|:-----|:------------|
| `apnea_detection_extracted/apnea_detection_pipeline.py` | ML detection training pipeline |
| `apnea_detection_extracted/best_apnea_detection_model.pkl` | ML detection model (Logistic Regression) |
| `Apnea Codes/APNEA/app.py` | Standalone FastAPI apnea prediction API (not integrated) |

---

## 11. Sepsis / Deterioration Risk Approach

### 11.1 Overview

**Files**: `backend/ml/sepsis_service.py`, `Apnea Codes/SEPSIS/sepsis_risk_pipeline.py`  
**Model**: `Apnea Codes/SEPSIS/best_sepsis_risk_regressor.pkl`  
**Documentation**: `Apnea Codes/SEPSIS/sepsis_risk_pipeline_documentation.md`

The sepsis module estimates a continuous **physiological deterioration score** (0.0–1.0, or 0%–100%) based on multi-system vital sign instability patterns.

> [!IMPORTANT]
> This module does **NOT** diagnose confirmed neonatal sepsis. It estimates sepsis-risk and systemic physiological deterioration only. Confirmed sepsis requires blood cultures, CBC, CRP, and other laboratory markers.

### 11.2 Model Details

| Property | Value |
|:---------|:------|
| **Algorithm** | Ridge Regression (selected best) |
| **Required Window** | 360 minutes (6 hours) |
| **Run Frequency** | Every 300 seconds (5 minutes) |
| **Output** | Continuous score (0–1), percentage (0–100%), risk level, clinical recommendation, active risk contributors |
| **Test RMSE** | 0.1190 |
| **Test R²** | 0.1072 |
| **Dashboard Agreement** | 71.0% (4-category: Low/Moderate/High/Critical) |

### 11.3 Risk Levels

| Score Range | Risk Level | Recommendation |
|:------------|:-----------|:--------------|
| 0.00–0.30 | Low | Routine nursing care |
| 0.31–0.60 | Moderate | Increase clinical observations |
| 0.61–0.80 | High | Urgent clinical review |
| 0.81–1.00 | Critical | **CRITICAL ALERT**: Immediate intervention |

### 11.4 Deterioration Score Components

The rule-generated target score sums contributions from:
- Temperature abnormality (< 36°C or > 38.5°C): +2 points
- Heart rate abnormality (tachycardia > 180 bpm or bradycardia < 100 bpm): +1 point
- Respiratory rate abnormality (tachypnea > 60 br/min): +1 point
- Moderate SpO₂ instability (< 90%): +1 point
- Severe SpO₂ instability (< 80%): +2 points
- Autonomic HRV decrease (RMSSD drop ≥ 30%): +2 points
- Escalating 6-hour apnea burden: +2 points
- **Maximum**: 11 points, normalized to [0.0, 1.0]

### 11.5 Integration

The sepsis prediction is **advisory only** — it does not trigger physical actuators. Results are:
- Stored in InfluxDB (`sepsis_predictions` measurement)
- Displayed on the dashboard with percentage, risk level, and active risk contributors
- Evaluated by the `sepsis_advisory.py` controller for status classification

---

## 12. SVS / Vibration Mattress Module

### 12.1 Purpose

The **Smart Vibratory Stimulation (SVS)** system provides two modes of haptic intervention:

1. **Prevention Mode**: Gentle stochastic vibration on 4 mattress motors when ML predicts elevated apnea risk (Medium/High). Aims to stimulate the infant's respiratory center and prevent an upcoming breathing pause.
2. **Rescue Mode**: Strong sustained vibration on a single dedicated motor when rule-based detection confirms active apnea. Aims to stimulate spontaneous breathing recovery.

### 12.2 Hardware

| Component | Details |
|:----------|:--------|
| **Microcontroller** | Arduino Uno (connected via USB serial to Pi) |
| **I2C Multiplexer** | TCA9548A (address 0x70) |
| **Haptic Drivers** | 5× DRV2605L (address 0x5A on each mux channel) |
| **Motors** | LRA (Linear Resonant Actuator) vibration motors |
| **Channels 0–3** | SVS prevention motors |
| **Channel 4** | Rescue vibration motor |
| **Baud Rate** | 115200 |

### 12.3 Arduino Firmware

**File**: `arduino/vibration_controller/vibration_controller.ino`

**Serial Protocol** (newline-terminated text commands):

| Command | Response | Action |
|:--------|:---------|:-------|
| `SVS_START` | `OK:SVS_START` | Start stochastic vibration on channels 0–3 |
| `SVS_STOP` | `OK:SVS_STOP` | Stop SVS |
| `RESCUE_START` | `OK:RESCUE_START` | Start rescue vibration on channel 4 |
| `RESCUE_STOP` | `OK:RESCUE_STOP` | Stop rescue vibration |
| `STOP_ALL` | `OK:STOP_ALL` | Emergency stop all channels |
| `PING` | `OK:PING` | Connection check |
| `STATUS` | `STATUS:{...}` | JSON status of SVS/rescue active states |

**SVS Stochastic Pattern**: Every 300–800 ms (randomized interval), each of the 4 SVS channels has a 60% probability of firing a randomly selected haptic effect from a library of 6 DRV2605L effects (Strong Click, Strong Buzz, Buzz, Pulsing Strong, Transition Hum, Transition Ramp Down).

**Rescue Pattern**: Channel 4 continuously re-triggers a Strong Buzz effect every 1000 ms for sustained vibration.

### 12.4 Prevention State Machine

**File**: `backend/control/apnea_prevention.py`  
**Documentation**: `system_logic.md`

```
States: IDLE → PREVENTION_ACTIVE → COOLDOWN → IDLE
                     ↓
              EMERGENCY_STOPPED (on confirmed apnea)
                     ↓
                   IDLE (on caregiver acknowledgment)
```

| State | Trigger | Duration | Vibration |
|:------|:--------|:---------|:----------|
| `IDLE` | System startup | — | OFF |
| `PREVENTION_ACTIVE` | Medium/High ML prediction | 10 minutes | ON 10s / OFF 20s cycle |
| `COOLDOWN` | Session timer expires | 5 minutes | OFF |
| `EMERGENCY_STOPPED` | Confirmed apnea detected | Until acknowledged | OFF (rescue on separate channel) |

**Key Rules**:
- Repeated elevated predictions during an active session do **NOT** restart the timer.
- Confirmed apnea detection **immediately** cancels any active prevention session.
- Rescue vibration lasts 20 seconds, then enters `EMERGENCY_STOPPED`.
- The state machine is non-blocking (uses `tick()` with time-based checks, no sleep calls).

### 12.5 Pi-Arduino Communication

**File**: `backend/actuators/arduino_vibration_client.py`

The `ArduinoVibrationClient` wraps serial communication with the Arduino. When `ARDUINO_SERIAL_ENABLED=true`, it sends text commands over USB. When disabled, commands are logged but not sent. The client is initialized in `backend/control/system_state.py` alongside the GPIO actuator driver.

---

## 13. Configuration and Environment

### 13.1 Required `.env` Variables

Create a `.env` file by copying the template:
```bash
cp .env.example.pi .env
```

**Essential variables**:

| Variable | Description | Example |
|:---------|:------------|:--------|
| `INFLUX_URL` | InfluxDB server URL | `<INFLUX_URL>` |
| `INFLUX_TOKEN` | InfluxDB API token | `<INFLUX_TOKEN>` |
| `INFLUX_ORG` | InfluxDB organization | `NeoGuard` |
| `INFLUX_BUCKET` | InfluxDB bucket name | `sensor_data` |
| `PATIENT_ID` | Active patient identifier | `baby_001` |
| `INCUBATOR_ID` | Incubator identifier | `incubator_01` |
| `SIMULATION_MODE` | `false` for real hardware | `false` |
| `GPIO_ENABLED` | `true` to activate GPIO pins | `true` |
| `ARDUINO_SERIAL_ENABLED` | `true` for Arduino vibration | `true` |
| `ARDUINO_SERIAL_PORT` | Serial device path | `/dev/ttyACM0` |

### 13.2 Python Packages

**Backend** (`requirements.txt`):
```
flask>=2.0.0, flask-cors>=3.0.0, influxdb-client>=1.30.0, fastapi>=0.100.0,
uvicorn>=0.20.0, python-dotenv>=1.0.0, httpx>=0.24.0, pydantic>=2.0,
scikit-learn>=1.0, joblib>=1.1.0, numpy>=1.20
```

**Raspberry Pi hardware** (`requirements_pi.txt`):
```
influxdb-client>=1.30.0, python-dotenv>=1.0.0, adafruit-blinka,
adafruit-circuitpython-sht31d, smbus2, numpy, sparkfun-qwiic-max3010x,
sparkfun-qwiic-i2c, requests
```

**ML Training** (`Apnea Codes/requirements.txt`):
```
numpy>=1.24, pandas>=2.0, scikit-learn>=1.3, matplotlib>=3.7, seaborn>=0.12,
joblib>=1.3, xgboost>=2.0, scipy>=1.10, wfdb>=4.1.0, jupyter>=1.0.0
```

### 13.3 Raspberry Pi Setup Requirements

- I2C enabled via `raspi-config` → Interface Options → I2C → Yes
- I2C bus 3 configured (SDA = GPIO23 / pin 16, SCL = GPIO24 / pin 18) — or use bus 1 (default pins 3/5)
- Python 3.10+ virtual environment
- User in `dialout` group for Arduino serial access: `sudo usermod -aG dialout pi`
- Arduino Uno with `vibration_controller.ino` firmware uploaded

---

## 14. How to Run the System

### 14.1 Raspberry Pi Deployment

**Step 1 — Install dependencies**:
```bash
cd ~/neoguard-nicu-monitor
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -r requirements_pi.txt
```

**Step 2 — Configure environment**:
```bash
cp .env.example.pi .env
nano .env  # Fill in InfluxDB URL, token, and hardware settings
```

**Step 3 — Verify I2C sensors**:
```bash
i2cdetect -y 3  # Should show 0x44 (SHT31) and 0x57 (MAX30102)
```

**Step 4 — Start sensor telemetry** (Terminal 1):
```bash
python sensor_writer_influx.py \
  --patient-id baby_001 \
  --incubator-id incubator_01 \
  --i2c-bus 3 \
  --write-interval 1.0 \
  --backend-url http://localhost:8000 \
  --enable-apnea-detection-call
```

**Step 5 — Start backend** (Terminal 2):
```bash
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

**Step 6 — Start frontend** (Terminal 3, optional on Pi):
```bash
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

### 14.2 Local PC Development

```bash
# Start InfluxDB locally (http://localhost:8086)
# Seed demo data:
python backend/dev_tools/seed_influx_demo_data.py --scenario sepsis

# Start data simulator:
python data_writer.py

# Start backend:
python -m uvicorn backend.main:app --port 8000 --host 127.0.0.1

# Start frontend:
cd frontend && npm install && npm run dev
```

### 14.3 Production systemd Services

The deployment documentation (`docs/run_raspberry_pi.md`) provides systemd service files for automatic startup:
- `neoguard-sensor.service` — Sensor telemetry daemon
- `neoguard-backend.service` — FastAPI backend + control loop

### 14.4 Running Tests

```bash
python -m pytest backend/tests -v
# Expected: 165 tests passed
```

---

## 15. Final Data Flow

The complete end-to-end data flow through the NeoGuard system:

1. **Baby is placed inside the incubator** with MAX30102 (finger/toe) and SHT31 (incubator air) sensors connected via I2C.

2. **`sensor_writer_influx.py` runs continuously on the Raspberry Pi**:
   - Reads MAX30102 at ~100 Hz (PPG waveform) → calculates HR and SpO₂ every second.
   - Reads SHT31 every second → gets temperature and humidity with CRC verification.
   - Writes `physiological_vitals`, `incubator_environment`, and `system_status` to InfluxDB.
   - Optionally forwards live readings to the backend's apnea detection API.

3. **The FastAPI backend control loop runs every 3 seconds**:
   - Queries InfluxDB for latest vitals and environment data.
   - Runs **rule-based apnea detection** → classifies state (no_apnea / warning / apnea_event / critical_event).
   - If `rescue_action_requested` → sends `RESCUE_START` to Arduino → single motor vibrates for 20 seconds.
   - Every 60s: Runs **ML apnea prediction** (XGBoost) on 7.5-minute feature window → if Medium/High risk → sends `SVS_START` to Arduino → 4 motors begin stochastic vibration for 10 minutes.
   - Every 300s: Runs **ML sepsis prediction** (Ridge) on 6-hour window → stores advisory result.
   - Evaluates temperature → controls heater (ON below 36.2°C, OFF above 36.7°C) and fan via GPIO.
   - Evaluates humidity → controls humidifier relay (ON below 40%, OFF above 60%) via GPIO.
   - Logs all state transitions and events to InfluxDB.

4. **InfluxDB stores all time-series data** on the server.

5. **The React dashboard polls `GET /api/patients` every 3 seconds**:
   - Displays real-time vitals (HR, SpO₂, temperature, humidity).
   - Shows apnea detection state with severity, reasons, and recommended actions.
   - Shows SVS/rescue vibration state machine status and timers.
   - Shows ML prediction results (apnea risk %, sepsis deterioration %).
   - Shows thermal and humidity controller states.
   - Shows event history log.

6. **Clinical staff** view the dashboard on a PC, tablet, or phone browser. Emergency alerts are displayed as animated floating banners. The dashboard shows the InfluxDB connection status.

---

## 16. Major Updates Compared to Earlier Report

Based on careful analysis of the repository contents and documentation, the following updates and changes are documented:

### 16.1 Apnea Detection: ML → Rule-Based (v3)

**Previous approach** (documented in `apnea_detection_documentation.md` version history): ML-based detection using trained classifiers (Logistic Regression, XGBoost) on windowed features.

**Current approach**: Rule-based detection v3 using deterministic clinical thresholds. The ML detection models and training pipelines are retained in the repository for research documentation but are explicitly marked as "Research only — not used by real-time service."

**Rationale**: Clear clinical thresholds, severe class imbalance (99.0% no_apnea), safety/transparency requirements, and no retraining dependency.

### 16.2 Respiration Monitoring: Radar References → Camera Architecture

The `neoguard_config.py` configuration contains a `RADAR_SETTLING_DELAY_SEC` parameter and the ML pipeline documentation references "radar-derived RR" as a future sensor. The current detection architecture is designed around **camera-based marker tracking** providing `time_since_last_breath_sec` for real-time pause detection, as documented in the apnea detection specification (dated 2026-06-11).

### 16.3 Vibration System: GPIO → Arduino Serial

The `neoguard_config.py` notes: *"The old GPIO_PIN_VIBRATOR is retained for backward compatibility but is NOT used in the active vibration control path."* Vibration motors are now controlled via **Arduino Uno serial communication** using 5× DRV2605L haptic drivers through a TCA9548A I2C multiplexer, supporting both stochastic SVS prevention and sustained rescue vibration modes.

### 16.4 System Architecture: Edge + Server Deployment

The system now runs as a distributed architecture:
- **Raspberry Pi**: Sensor telemetry, backend control loop, GPIO actuators, Arduino serial.
- **DigitalOcean Server**: InfluxDB, FastAPI backend (can also run on Pi), React frontend (Nginx).

### 16.5 Backend: Flask → FastAPI with Background Control Loop

The `requirements.txt` still lists Flask, but the actual application uses **FastAPI** with `uvicorn` as the ASGI server. The backend includes a lifespan-managed background control loop that runs all decision logic, ML inference, and actuator control autonomously every 3 seconds.

### 16.6 Humidity Control Added

A humidity monitoring and humidifier relay control system was implemented with hysteresis logic (ON below 40%, OFF above 60%), including dashboard display and event logging.

### 16.7 Thermal Control Added

A temperature-based heater/fan hysteresis control system was implemented with safety buzzer for warning/critical temperatures. The fan continues running 30 seconds after heater shutdown to dissipate residual heat.

### 16.8 Comprehensive Testing

The backend includes **165 automated unit tests** covering configuration defaults, validation, environment overrides, HAL startup/shutdown, state transitions, logging, factory patterns, prevention state machine, vibration cycling, cooldown, API status, and simulation logging.

### 16.9 Frontend: Full Dashboard Implementation

The React + Vite + TypeScript dashboard was fully implemented with:
- Patient list with alarm status badges
- Detailed patient view with detection, prevention, thermal, humidity panels
- ML prediction display (apnea + sepsis)
- Event history log
- Developer simulation controls
- InfluxDB connection status indicator
- Automatic fallback to simulated data mode

### 16.10 InfluxDB: Comprehensive Event Logging

All system events (detection transitions, actuator changes, temperature/humidity status changes, ML predictions) are now persisted to InfluxDB as time-series measurements, enabling historical analysis and audit trails.

---

## 17. Current Limitations

1. **SpO₂ calibration**: The MAX30102 SpO₂ calculation uses a simple ratio-of-ratios formula (`SpO₂ = 110 - 25 × R`). This is a prototype estimation and is **not clinically calibrated**. Medical-grade SpO₂ requires device-specific calibration curves.

2. **Heart rate accuracy**: Beat detection uses a simple peak-over-average algorithm. Clinical pulse oximeters use more sophisticated signal processing (filtering, adaptive thresholds, motion artifact rejection).

3. **Synthetic SpO₂ in ML models**: The apnea prediction model was trained with synthetic SpO₂ features generated from physiological rules. Real PPG-derived SpO₂ data must be validated.

4. **Small training dataset**: ML models were trained on data from only 10 preterm infants from the PhysioNet database. Larger clinical populations are needed for validation.

5. **Camera respiration not fully deployed**: While the detection architecture is designed for camera-based breathing data, the complete camera streaming pipeline is not found as a standalone script in the repository. The system currently uses RR-based proxy or simulation for pause detection.

6. **Sepsis model R² limitation**: The Ridge Regression sepsis model achieves R² = 0.1072 on held-out test infants, indicating limited explained variance. Dashboard-level agreement is 71.0%.

7. **Test scripts remain in repository**: `read_sensors_backend_format.py`, `db_init_jana.py`, and `sht31_max30102_influx (1).py` are earlier/test scripts retained for reference.

8. **Manual deployment setup**: Server deployment requires manual Nginx configuration, systemd service creation, and SSL certificate setup.

9. **Single patient focus**: The current system loop processes one `PATIENT_ID`. Multi-patient support would require architectural changes to the control loop.

10. **No clinical validation**: The entire system is an MVP proof-of-concept. Clinical deployment requires regulatory approval, IRB-approved clinical trials, and validation by qualified medical personnel.

---

## 18. Future Work

Based on the current repository state, the following future work directions are realistic and aligned with the project:

1. **Camera respiration deployment**: Complete the camera-based marker tracking pipeline and integrate it with the `sensor_writer_influx.py` to provide real-time `time_since_last_breath_sec` directly from the Pi camera module.

2. **SpO₂ clinical calibration**: Replace the prototype SpO₂ formula with a device-specific calibration curve derived from comparison with a reference pulse oximeter.

3. **Real SpO₂ model validation**: Retrain the apnea prediction model with real PPG-derived SpO₂ data and validate performance against the current synthetic SpO₂ results.

4. **Adaptive detection thresholds**: Implement patient-specific baseline learning for apnea detection thresholds, adapting to individual infant physiology rather than fixed population-level thresholds.

5. **Multi-patient support**: Extend the backend control loop to handle multiple concurrent patients with independent state machines, prediction schedules, and actuator assignments.

6. **Temporal modeling**: Investigate sequential ML models (LSTM, Transformer) that capture temporal dependencies across consecutive windows for improved prediction accuracy.

7. **Clinical validation**: Conduct prospective clinical trials in a NICU setting to validate system accuracy, false alarm rates, and clinical utility.

8. **Edge ML inference**: Deploy ML models directly on the Raspberry Pi using optimized inference (ONNX, TensorFlow Lite) to reduce server dependency and improve latency.

9. **Alarm fatigue reduction**: Implement intelligent alarm suppression algorithms that consider the clinical context, trend analysis, and severity escalation patterns.

10. **Medical device regulatory pathway**: Prepare documentation and testing required for medical device certification (e.g., FDA 510(k) or CE marking).

---

## 19. Conclusion

The Cognitive Incubator (NeoGuard) project represents a comprehensive, multi-layered neonatal ICU monitoring and decision-support system that has evolved from an initial conceptual design to a functional prototype with real hardware integration, deployed backend services, and an interactive web dashboard.

The **updated implementation** introduces several significant architectural improvements:

- A **dual-layer apnea handling system** that separates real-time rule-based detection (for immediate rescue intervention) from ML-based prediction (for preventive stimulation), ensuring both safety-critical responsiveness and intelligent early warning.
- A **closed-loop actuation system** that directly translates ML predictions and detection events into physical responses: SVS mattress vibration (via Arduino-controlled DRV2605L motors), thermal regulation (via GPIO-controlled heater/fan), and environmental control (via GPIO-controlled humidifier).
- A **full-stack deployment architecture** spanning edge computing (Raspberry Pi with I2C sensors), time-series database (InfluxDB), REST API backend (FastAPI), and web frontend (React dashboard) — all connected and operating autonomously.
- A **centralized configuration system** that makes all thresholds, timing values, and hardware assignments environment-variable-configurable, supporting safe transitions between simulation and real hardware modes.

The system successfully demonstrates the feasibility of an intelligent neonatal incubator that goes beyond passive monitoring to provide **predictive intelligence** and **automated intervention** — the core attributes that make it "cognitive." While clinical validation remains necessary before any deployment, the prototype establishes a robust, scientifically grounded, and extensible framework for advancing neonatal care technology.

---

*This documentation was generated by analyzing all code scripts, configuration files, and existing `.md` documentation files in the Cognitive-Incubator repository. All script paths, measurements, thresholds, and architectural descriptions are based strictly on the repository contents. No modules were invented or assumed beyond what is present in the codebase.*
