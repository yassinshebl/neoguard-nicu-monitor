# NeoGuard Deployment Environment Guide

This document explains how to deploy NeoGuard on two machines — a **Raspberry Pi** (hardware edge node) and a **remote server** (API + dashboard) — and how the system ensures the server can **never** accidentally control physical actuators.

---

## Architecture Overview

```mermaid
graph TB
    subgraph "Raspberry Pi 5 (Edge Node)"
        SENSORS["I2C Sensors (bus 3)<br/>MAX30102 + SHT31"]
        CAMERA["Camera<br/>Marker Tracking (Picamera2)"]
        SVS["I2S Audio<br/>4x MAX98357A → 4x LRA actuators"]
        ADXL["ADXL345 (bus 3, 0x53)<br/>Mattress vibration verify"]
        GPIO["GPIO Pins<br/>Heater, Fan, Humidifier, Buzzer"]
        SW["sensor_writer_influx.py"]
        CAM_SVC["camera_respiration_service.py"]
    end

    subgraph "Remote Server (galalabot.app)"
        NGINX["Nginx Reverse Proxy"]
        SRV_BACKEND["FastAPI Backend<br/>(API-only, no hardware)"]
        FRONTEND["React Dashboard<br/>(static files)"]
        INFLUX["InfluxDB"]
    end

    subgraph "User Browser"
        BROWSER["Web Browser"]
    end

    SENSORS --> SW
    CAMERA --> CAM_SVC
    SW -->|"HTTPS write sensor_data"| INFLUX
    CAM_SVC -->|"HTTPS write camera_respiration"| INFLUX
    SVS -->|"controlled by AudioSVSController"| GPIO

    BROWSER -->|"HTTPS"| NGINX
    NGINX --> FRONTEND
    NGINX -->|"/api/*"| SRV_BACKEND
    NGINX -->|"influxdb.galalabot.app"| INFLUX
    SRV_BACKEND -->|"Read only"| INFLUX
```

---

## Deployment Roles

### Raspberry Pi Role

The Pi runs:

- **Physical sensors** (MAX30102 PPG, SHT31 temperature/humidity) on I2C bus 3
- **Camera respiration module** (`camera_respiration_service.py`) — tracks marker, detects breathing pauses
- **AudioSVSController** — stochastic I2S audio → 4x MAX98357A amplifiers → 4x LRA prevention actuators
- **ADXL345 accelerometer** (bus 3, 0x53) — mattress vibration verification only
- **GPIO control** (heater, fan, humidifier, buzzer relays)
- **InfluxDB writing** (`sensor_writer_influx.py` + `camera_respiration_service.py`)
- **Background control loop** (thermal, humidity, breathing, prevention state machines)

**Not used:** Arduino, DRV2605L, radar. Prevention vibration uses MAX98357A I2S audio only.

#### Pi Setup

```bash
cd "neoguard-nicu-monitor (updated) (last)"
cp .env.pi.example .env
# Edit .env and paste your InfluxDB token
```

#### Key Pi Environment Variables

```env
DEPLOYMENT_ROLE=raspberry_pi
ENABLE_CONTROL_LOOP=true
SIMULATION_MODE=false
GPIO_ENABLED=true
SVS_AUDIO_ENABLED=true
SVS_AUDIO_DEVICE_ID=1
ENABLE_CAMERA_INFLUX=true
MARKER_COLOR=blue
CAMERA_HEADLESS=true
```

#### Install Pi Dependencies

```bash
pip install -r requirements_pi.txt
```

#### Run Sensor Writer

```bash
python sensor_writer_influx.py \
  --patient-id baby_001 \
  --incubator-id incubator_01 \
  --i2c-bus 3 \
  --write-interval 1.0 \
  --backend-url https://neoguard.galalabot.app \
  --enable-apnea-detection-call
```

---

### Server Role

The server runs:

- **Backend API** (FastAPI serving REST endpoints)
- **Frontend dashboard** (React/Vite static build served by Nginx)
- **InfluxDB data access** (read sensor data, read/write events)
- **ML prediction endpoints** (apnea + sepsis model inference)
- **NO actuator control**
- **NO GPIO access**
- **NO Arduino serial**
- **NO SVS audio** (no MAX98357A, no LRA actuators)
- **NO camera** sensor reading

#### Server Setup

```bash
cd "neoguard-nicu-monitor (updated) (last)"
cp .env.server.example .env
# Edit .env and paste your InfluxDB token
```

#### Key Server Environment Variables

```env
DEPLOYMENT_ROLE=server
ENABLE_CONTROL_LOOP=false
SIMULATION_MODE=true
GPIO_ENABLED=false
SVS_AUDIO_ENABLED=false
ENABLE_CAMERA_INFLUX=false
```

#### Install Server Dependencies

```bash
pip install -r requirements.txt
```

#### Run Server Backend

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

---

## Important Safety Rule

> **The server must NEVER directly control actuators.**
>
> Only the Raspberry Pi controls the physical system.

This is enforced by:

1. **`DEPLOYMENT_ROLE=server`** — The backend reads this and skips hardware initialization entirely.
2. **`ENABLE_CONTROL_LOOP=false`** — The background control loop (which drives actuators) never starts.
3. **`SIMULATION_MODE=true`** — Even if code accidentally reaches the actuator factory, it creates a `SimulationActuatorDriver` that only logs.
4. **`GPIO_ENABLED=false`** — Double safety: GPIO pins are never accessed.
5. **`SVS_AUDIO_ENABLED=false`** — `AudioSVSController` stays in its safe no-op mode; no audio device is opened.

---

## Prevention Buttons on the Server

The frontend dashboard has prevention buttons:
- **Enable Prevention**
- **Disable Prevention**
- **Acknowledge Emergency**

On the server, these buttons update the server's in-memory `prevention_manager` state, which uses a `SimulationActuatorDriver`. This means:

- ✅ Dashboard state updates correctly
- ✅ Status API reflects the change
- ❌ **No physical actuators are triggered**

To control real actuators, these commands must reach the Pi's backend. Currently, the Pi runs its own independent control loop that makes actuator decisions based on sensor data and ML predictions.

### Future: Server-to-Pi Command Bridge

A future implementation may add a command bridge so the server frontend can send commands to the Pi. Options include:

- **MQTT** — Lightweight pub/sub messaging
- **WebSocket** — Real-time bidirectional connection
- **REST polling** — Pi polls server for pending commands
- **InfluxDB command bucket** — Write commands to a shared bucket

This is **NOT implemented yet**. The Pi currently operates autonomously.

---

## Patient ID Standardization

The active testing patient is standardized to:

```
baby_001
```

This is consistent across:
- Pi sensor writer (`--patient-id baby_001`)
- Backend config (`PATIENT_ID=baby_001`)
- Frontend dashboard queries
- InfluxDB data tags
- All documentation

---

## Committee Demo Mode (Optional)

Committee Demo Mode lets the dashboard seed a complete backdated raw telemetry
timeline so the **real** apnea/sepsis models run on it via the normal Pi system loop
— without shortening model windows or needing SSH access. It is **additive and
opt-in**: when no demo is active, live operation is unchanged.

| Variable | Default | Purpose |
|----------|:-------:|---------|
| `DEMO_MODE_ENABLED` | `false` | Master switch for the demo seed/reset endpoints |
| `DEMO_SOURCE_TAG` | `committee_demo` | `source` tag on every seeded point (isolates demo from live data) |
| `DEMO_CONTEXT_TTL_SEC` | `900` | Seconds a demo context stays active before auto-expiry |

The demo **seed/reset** endpoints return **HTTP 403** unless `ENABLE_SCENARIO_TESTING=true`
**or** `DEMO_MODE_ENABLED=true`. For a committee run on the Pi:

```env
DEPLOYMENT_ROLE=raspberry_pi
ENABLE_CONTROL_LOOP=true
ENABLE_SCENARIO_TESTING=true
DEMO_MODE_ENABLED=true
THRESHOLD_PROFILE=bench_23yo_servo
PREVENTION_ENABLED=true
```

Seeded points are isolated from live sensor data by their `source=committee_demo` and
unique `timeline_id` tags; live latest/window queries exclude them, so demo data never
pollutes live vitals, thermal/humidity control, or live ML. Full details:
[`docs/committee_demo_mode.md`](docs/committee_demo_mode.md).

---

## Environment File Reference

| File | Machine | Purpose |
|------|---------|---------|
| `.env.pi.example` | Raspberry Pi | Copy to `.env` on the Pi |
| `.env.server.example` | Server | Copy to `.env` on the server |
| `frontend/.env.production.example` | Server | Copy to `frontend/.env.production` |
| `frontend/.env.development.example` | Dev machine | Copy to `frontend/.env.development` |
