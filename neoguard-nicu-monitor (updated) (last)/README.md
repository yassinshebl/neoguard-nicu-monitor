# NeoGuard Neonatal ICU (NICU) Telemetry Monitor & Actuator Control

Welcome to **NeoGuard**, an integrated physical neonatal ICU patient telemetry monitor, machine learning warning system, and automated actuator control system designed to detect early clinical deterioration risks (Apnea and Sepsis deterioration scoring) from continuous real-time sensor streams and respond dynamically using physical feedback loops.

---

## Key System Features

- **Rule-Based Apnea Detection (camera-only)**: Real-time classification from the camera-derived breathing pause into 4 severity levels: `no_apnea`, `warning_pause` (pause ≥10s), `apnea_event` (≥20s), and `critical_event` (≥30s). Detection relies **solely on the camera** — PPG heart-rate/SpO₂ are still displayed and stored but are **not** used to classify apnea (bradycardia/desaturation and the short-pause ABH combo were removed). Outputs `rescue_action_requested` to trigger physical rescue vibration, `is_actionable` for dashboard alerts, and `data_quality` metrics.
- **ML Apnea Prediction (Random Forest)**: Runs every 60 seconds on a 7.5-minute feature window. Predicts future apnea risk (`Low`/`Medium`/`High`) and triggers preventive SVS mattress vibration when elevated.
- **ML Sepsis Prediction (Ridge Regression)**: Runs every 300 seconds on a 6-hour feature window. Outputs physiological deterioration percentage, risk level (`Low`/`Moderate`/`High`/`Critical`), and clinical recommendations.
- **SVS Prevention Vibration State Machine**: When ML predicts medium/high apnea risk, starts a 10-minute SVS session on 4 mattress LRA actuators (stochastic ON/OFF pattern via I2S audio). Includes 5-minute cooldown. Does NOT restart on repeated predictions.
- **Termination Burst (Priority Override)**: When confirmed apnea is detected by the rule engine, any active SVS session is immediately cancelled and a short fixed-frequency termination burst (default 4s @ 250Hz) fires via a separate `TerminationActuatorController` (MAX98357A + VLV101040A LRA, ALSA/`aplay`). This is NOT SVS at a stronger amplitude — it's an independent actuator path. Priority: Detection ALWAYS overrides Prediction.
- **Hysteresis Thermal Controller**: Controls heater (`GPIO 12`) and fan (`GPIO 17`) using hysteresis deadband logic (ON below 36.2°C, OFF above 36.7°C). Fan continues running 30s after heater shutdown to dissipate residual heat. Safety buzzer (`GPIO 23`) sounds on critical temperatures.
- **Humidity Monitor & Humidifier Control**: Controls humidifier relay (`GPIO 27`) using hysteresis (ON below 40% RH, OFF above 60% RH). Dashboard warnings at 70%+.
- **Audio SVS Vibration Controller (prevention only)**: Raspberry Pi 5 drives 4x MAX98357A I2S audio amplifiers, each powering one LRA prevention actuator in the mattress. `AudioSVSController` generates a stochastic sine waveform (randomised frequency 140–170 Hz, amplitude 0.08–0.16) via `sounddevice`. No Arduino is involved.
- **Termination Actuator Controller (confirmed apnea only)**: A separate, independent controller — `TerminationActuatorController` — drives a MAX98357A + VLV101040A LRA via ALSA `aplay` with a short fixed-frequency AC sine burst (default 250 Hz, 4s, amplitude capped at 0.20). Never reuses SVS hardware logic; never DC; never GPIO.
- **InfluxDB System Event Logging**: All state transitions, detection events, actuator changes, prediction results, and clinical alarms are persisted to InfluxDB time-series measurements.
- **Read-Only GET Endpoints**: All GET API endpoints are strictly read-only — they never trigger actuator state changes. Actuator control is exclusive to the background system loop.
- **No Fake Default Sensor Values**: When InfluxDB returns no data, the API propagates `null` values to the frontend instead of masking failures with hardcoded defaults. The dashboard handles "No data" states gracefully.
- **Interactive Simulation Controls**: Developer overlays in the frontend to trigger apnea, sepsis, thermal, and humidity overrides for testing.
- **Committee Demo Mode (opt-in)**: A dashboard panel seeds a complete, backdated raw telemetry timeline (`source=committee_demo`, unique `timeline_id`) so the **real** apnea/sepsis models run on the seeded data via the normal Pi system loop — **without shortening the 7.5-min / 6-hour windows** and without SSH access. Live and demo data never mix, SVS only starts through the normal prevention logic, and sepsis stays advisory. Gated behind `ENABLE_SCENARIO_TESTING`/`DEMO_MODE_ENABLED` (403 otherwise). See [**Committee Demo Mode**](docs/committee_demo_mode.md).

---

## Project Structure

```text
neoguard-nicu-monitor/
├── backend/
│   ├── main.py                          # FastAPI entrypoint + lifespan
│   ├── config.py                        # InfluxDB connection config
│   ├── neoguard_config.py               # Central configuration (all thresholds)
│   ├── actuators/
│   │   └── driver.py                    # HAL: SimulationDriver / RaspberryPiGPIODriver
│   ├── control/
│   │   ├── system_loop.py               # Background control loop (3s interval)
│   │   ├── system_state.py              # Singleton state instances
│   │   ├── apnea_prevention.py          # SVS + Rescue state machine
│   │   ├── breathing_monitor.py         # Rolling-window breath detection
│   │   ├── thermal_controller.py        # Heater/fan hysteresis
│   │   ├── humidity_monitor.py          # Humidifier hysteresis
│   │   └── sepsis_advisory.py           # Sepsis risk classification
│   ├── ml/
│   │   ├── apnea_detection_service.py   # Rule-based apnea detection v3
│   │   ├── apnea_service.py             # ML apnea prediction (Random Forest)
│   │   ├── sepsis_service.py            # ML sepsis prediction (Ridge)
│   │   ├── feature_extraction.py        # Time-series feature engineering
│   │   └── model_loader.py              # Pickle model loading
│   ├── db/
│   │   ├── influx_client.py             # InfluxDB read/write client
│   │   └── event_logger.py              # System event persistence
│   ├── routes/
│   │   ├── patients.py                  # GET /api/patients (read-only)
│   │   ├── system_status.py             # GET /api/system/status (read-only)
│   │   ├── predictions.py               # POST/GET ML prediction endpoints
│   │   ├── apnea_detection.py           # POST/GET detection endpoints
│   │   ├── prevention.py                # POST enable/disable/acknowledge
│   │   ├── simulation.py                # POST simulation overrides
│   │   ├── demo.py                      # Committee demo seed/reset/status (gated)
│   │   └── vitals.py, health.py, events.py, debug.py
│   └── tests/                           # 165 unit tests (pytest)
├── frontend/
│   ├── components/
│   │   ├── Dashboard.tsx                # Patient list overview
│   │   ├── PatientDetail.tsx            # Detailed patient view
│   │   ├── DetectionPanel.tsx           # Live apnea detection card
│   │   ├── PreventionPanel.tsx          # SVS/Rescue status card
│   │   ├── HumidityPanel.tsx            # Humidity + humidifier card
│   │   ├── DemoPanel.tsx                # Committee Demo Mode controls
│   │   └── ...                          # ThermalPanel, EventLog, SimulationPanel
│   └── services/api.ts                  # Frontend API integration
├── pi_services/
│   ├── camera/camera_respiration_service.py   # Camera marker tracking → InfluxDB
│   ├── svs/audio_svs_controller.py            # PREVENTION: I2S → 4x MAX98357A → 4x LRA actuators
│   └── termination/termination_actuator_controller.py
│                                               # TERMINATION (confirmed apnea): ALSA → MAX98357A → VLV101040A LRA
├── sensor_writer_influx.py              # Pi sensor → InfluxDB stream
├── data_writer.py                       # Local PC data simulator
└── docs/
    ├── run_local.md                     # Local PC development guide
    ├── run_raspberry_pi.md              # Full hardware deployment guide
    ├── integration_audit.md             # Architecture reference
    └── server_deployment_log.md         # Cloud deployment log
```

---

## Quick Start & Deployment Guides

| Guide | Description |
|:------|:------------|
| 💻 [**Local PC Development Setup**](docs/run_local.md) | InfluxDB setup, data simulation, FastAPI backend, React dashboard |
| 🍓 [**Raspberry Pi Hardware Deployment**](docs/run_raspberry_pi.md) | Full wiring, GPIO config, I2S/MAX98357A audio SVS, sensor streaming, systemd services |
| 🌐 [**Server Deployment Log**](docs/server_deployment_log.md) | DigitalOcean cloud deployment configuration |
| 📋 [**Integration Audit**](docs/integration_audit.md) | InfluxDB schema, ML model specs, API contract |
| 🗑️ [**InfluxDB Delete & Reinitialize**](docs/influxdb_reset.md) | How to wipe the bucket clean and reseed only the measurements NeoGuard actually uses |
| 🎓 [**Committee Demo Mode**](docs/committee_demo_mode.md) | How the demo test cases (s1–s4) work and how to run them from the dashboard or CLI |

---

## Running the Tests

```bash
python -m pytest backend/tests -v
```

Committee Demo Mode adds its own suite:

```bash
python -m pytest backend/tests/test_demo_mode.py -q
# 20 passed — query filters, live/demo isolation, context lifecycle, endpoint gating
```
