# NeoGuard Integration - Local PC Deployment Guide

This guide walks you through setting up and running the NeoGuard neonatal ICU monitoring dashboard, FastAPI ML prediction service, and InfluxDB database locally on your development machine.

---

## Architecture Diagram

```mermaid
graph TD
    React[React Web Dashboard] <--> |API HTTP / GET & POST| FastAPI[FastAPI Backend & Control Loop]
    FastAPI <--> |Query / Write system_events| InfluxDB[(InfluxDB v2)]
    DataWriter[data_writer.py / Simulator] --> |Write physiological_vitals & environment| InfluxDB
    Seeder[seed_influx_demo_data.py] -.-> |Seed historical trend data| InfluxDB
    FastAPI --> |GPIO / Simulation Log| Actuators[Actuators: Vibrator, Heater, Fan, Humidifier, Buzzer]
```

---

## 1. Prerequisites

Before starting, ensure your machine has the following tools installed:
- **Python**: Version `3.10` to `3.12` recommended.
- **Node.js**: Version `18` or newer (for the React Vite dashboard).
- **InfluxDB v2**: Local running instance (or cloud instance) listening on port `8086`.

---

## 2. Setting Up InfluxDB

1. Download and run InfluxDB v2 on your system:
   - On Windows, you can start it via `influxd.exe`.
2. Open the InfluxDB UI in your browser at `http://localhost:8086`.
3. Complete the initial setup:
   - **Organization**: `NeoGuard`
   - **Bucket**: `sensor_data`
   - **Username / Password**: Your preferred admin credentials.
4. Go to **Settings > API Tokens**, generate a new token with read/write access to the `sensor_data` bucket, and copy it.

---

## 3. Configuring the Backend

1. Navigate to the project directory:
   ```bash
   cd "neoguard-nicu-monitor (updated) (last)"
   ```
2. Create your local environmental file `.env` by copying our template:
   ```bash
   cp .env.example.local .env
   ```
3. Open `.env` and fill in the fields, paste your copied InfluxDB token into the `INFLUXDB_TOKEN` line:
   ```ini
   INFLUXDB_URL=http://localhost:8086
   INFLUXDB_TOKEN=PASTE_YOUR_COPIED_TOKEN_HERE
   INFLUXDB_ORG=NeoGuard
   INFLUXDB_BUCKET=sensor_data
   PATIENT_ID=baby_001
   ```
4. Install all backend python packages:
   ```bash
   pip install -r requirements.txt
   ```

---

## 4. Seeding Historical Data

To allow the Machine Learning models (especially the 6-hour sepsis model) to immediately output high-fidelity predictions, use our dev-tool seeder:
```bash
python backend/dev_tools/seed_influx_demo_data.py --scenario sepsis
```
This generates and writes 6 hours of realistic clinical trending data for patient `baby_001` straight to InfluxDB in under 30 seconds.

If you just created a fresh bucket and want the measurement schema/field
types established before seeding realistic trend data, run the clean-schema
seeder first:
```bash
python db_reset_clean_schema.py
```
See [**InfluxDB Delete & Reinitialize**](influxdb_reset.md) if you need to
wipe out an old/cluttered bucket (e.g. one seeded by the legacy
`db_init_jana.py`) and start from a clean slate.

---

## 5. Running the Backend Server

Start the FastAPI backend application on port `8000`:
```bash
python -m uvicorn backend.main:app --port 8000 --host 127.0.0.1
```
You can verify the backend is listening and healthy by checking the docs at `http://127.0.0.1:8000/docs` or checking the health check API:
```bash
curl http://127.0.0.1:8000/api/health
```

---

## 6. Running Live Stream Simulation

If you want to simulate a real-time hardware telemetry stream writing new data points every 5 seconds, run the background writer script:
```bash
python data_writer.py
```

---

## 7. Starting the React Web Frontend

1. Ensure the backend is running. In a new terminal window, navigate to the `frontend` subdirectory:
   ```bash
   cd frontend
   ```
2. Install all frontend dependencies inside the `frontend` folder:
   ```bash
   npm install
   ```
3. Run the Vite development web server:
   ```bash
   npm run dev
   ```
4. Open the displayed local link in your browser (usually `http://localhost:5173`).
5. click on **baby_001** to inspect live telemetry cards, run machine learning predictions, and view the AI clinical insights dashboard!

---

## 8. Running Backend Unit Tests

To run the automated test suite covering all state machine transitions, hysteresis thermal controls, and endpoints:
```bash
python -m pytest
```
All 165 tests should pass successfully.

---

## 9. Testing Simulation Overrides

Inside the **Patient Detail** page (after selecting a neonate on the dashboard), a dedicated **Developer Simulation Controls** panel is available:
- **Simulate Apnea Pause**: Forces a respiratory flatline to trigger the mattress vibration cycles.
- **Simulate Sepsis Score**: Adjust the slider and click "Apply" to test sepsis warnings.
- **Incubator Temperature / Humidity**: Overrides sensor values to verify the heater/fan hysteresis states and relative humidity alarms.
- **Reset**: Resets all active overrides, returning the system to normal telemetry mode.

---

## 10. Committee Demo Mode (Optional)

A separate **Committee Demo Mode** panel (above the simulation controls) seeds a
complete backdated raw telemetry timeline so the **real** apnea/sepsis models run on
it via the system loop — without shortening the 7.5-min / 6-hour windows. It is gated
and returns **403** unless you enable it:

```ini
ENABLE_SCENARIO_TESTING=true
# or
DEMO_MODE_ENABLED=true
```

Locally, the demo predictions are produced by the control loop, so run the backend
with `ENABLE_CONTROL_LOOP=true` (and `DEPLOYMENT_ROLE=raspberry_pi` to actually start
the loop) if you want to watch the model pick up the seeded timeline. You can also
seed a timeline directly from the CLI:

```bash
python backend/dev_tools/seed_ml_patient_timelines.py \
  --case s2 --use-active-patient --source committee_demo --allow-remote
```

Full walkthrough and the s1–s4 case descriptions:
[**Committee Demo Mode**](committee_demo_mode.md).
