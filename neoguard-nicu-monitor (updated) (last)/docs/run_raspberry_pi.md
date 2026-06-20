# NeoGuard — Raspberry Pi Deployment Guide

## Architecture

```
Raspberry Pi 5
  ├── sensor_writer_influx.py                    → MAX30102 (HR, SpO2) + SHT31 (temp, humidity) → InfluxDB
  ├── pi_services/camera/camera_respiration_service.py → Camera (marker tracking) → InfluxDB
  ├── pi_services/svs/audio_svs_controller.py    → PREVENTION: I2S → 4x MAX98357A → 4x LRA actuators
  └── pi_services/termination/termination_actuator_controller.py
                                                  → TERMINATION (confirmed apnea): ALSA/I2S → MAX98357A → VLV101040A LRA

Server (galalabot.app)
  └── backend/ FastAPI                           → reads InfluxDB → serves dashboard
```

**Camera replaces radar.** There is no radar in this project.
**MAX98357A I2S amplifiers replace Arduino/DRV2605L.** There is no Arduino for prevention or termination.
SVS (prevention) and termination (confirmed apnea) are two **separate, independent** actuator
controllers — termination does NOT reuse SVS at a stronger amplitude.
The **Raspberry Pi writes all sensor data**. The **server only reads and serves**.
The server must never open GPIO, serial ports, I2S audio, or I2C buses.

> **Hardware honesty note:** This software assumes the termination amplifier is
> routed to the selected ALSA device (`TERMINATION_ALSA_DEVICE`) or is otherwise
> physically isolated/enabled. If all MAX98357A amplifiers share the same I2S
> bus without channel/enable separation, all connected LRAs — prevention AND
> termination — may receive the same burst. Selecting a different ALSA device
> does NOT guarantee electrical isolation unless the hardware actually provides it.

---

## Prerequisites

### System packages
```bash
sudo apt update && sudo apt upgrade -y

# Camera (Picamera2 via apt only — NOT pip)
sudo apt install -y python3-picamera2

# Audio / I2S for MAX98357A
sudo apt install -y portaudio19-dev

# I2C tools (for verification)
sudo apt install -y i2c-tools

# ALSA tools (for termination burst playback via aplay)
sudo apt install -y alsa-utils

# Python build tools
sudo apt install -y python3-pip python3-venv
```

### Python packages
```bash
pip install -r requirements_pi.txt
# portaudio19-dev must be installed first (apt step above) for sounddevice
```

### I2C enable
```bash
sudo raspi-config
# → Interface Options → I2C → Enable
# Verify:
ls /dev/i2c-*   # should show /dev/i2c-3
```

### Camera enable
```bash
sudo raspi-config
# → Interface Options → Camera → Enable
```

---

## Environment setup

```bash
cp .env.pi.example .env
nano .env           # set INFLUX_TOKEN=<your token>
```

Key `.env.pi` variables:

| Variable | Value |
|----------|-------|
| `DEPLOYMENT_ROLE` | `raspberry_pi` |
| `ENABLE_CONTROL_LOOP` | `true` |
| `SIMULATION_MODE` | `false` |
| `INFLUX_URL` | `https://influxdb.galalabot.app` |
| `INFLUX_TOKEN` | *(your InfluxDB token — never commit this)* |
| `INFLUX_ORG` | `NeoGuard` |
| `INFLUX_BUCKET` | `sensor_data` |
| `PATIENT_ID` | `baby_001` |
| `I2C_BUS` | `3` |
| `MARKER_COLOR` | `blue` |
| `CAMERA_HEADLESS` | `true` |
| `ENABLE_CAMERA_INFLUX` | `true` |
| `SVS_AUDIO_ENABLED` | `true` |
| `SVS_AUDIO_DEVICE_ID` | `1` |
| `TERMINATION_ENABLED` | `true` |
| `TERMINATION_ALSA_DEVICE` | `plughw:2,0` |
| `TERMINATION_FREQUENCY_HZ` | `250` |
| `TERMINATION_DURATION_SEC` | `4` |
| `TERMINATION_AMPLITUDE` | `0.18` |
| `TERMINATION_RAMP_MS` | `100` |
| `ADXL_I2C_BUS` | `3` |
| `ADXL_ADDR` | `0x53` |

---

## Service 1 — MAX30102 + SHT31 sensor writer

Writes HR, SpO2, skin temperature, and air temperature/humidity to InfluxDB.

```bash
python sensor_writer_influx.py \
  --patient-id baby_001 \
  --incubator-id incubator_01 \
  --i2c-bus 3 \
  --write-interval 1.0
```

Or using `.env` defaults:
```bash
python sensor_writer_influx.py
```

---

## Service 2 — Camera respiration writer

Tracks a colored marker via camera to extract breathing pauses and respiration rate.
Writes to InfluxDB measurement: `camera_respiration`.

```bash
python pi_services/camera/camera_respiration_service.py \
  --patient-id baby_001 \
  --marker-color blue \
  --headless \
  --write-influx
```

Or using `.env` defaults (when `PATIENT_ID`, `MARKER_COLOR`, `ENABLE_CAMERA_INFLUX`, `CAMERA_HEADLESS` are set):
```bash
python pi_services/camera/camera_respiration_service.py
```

### Verify InfluxDB writes
```bash
python pi_services/camera/camera_respiration_service.py \
  --patient-id baby_001 \
  --marker-color blue \
  --headless \
  --write-influx \
  --json-output
```

Expected fields in InfluxDB `camera_respiration` measurement:
- `mean_rr`, `respiration_rate` (alias — for backend compatibility)
- `time_since_last_breath_sec`
- `max_pause_sec`
- `pause_count_10s`, `pause_count_20s`, `pause_count_30s`
- `breathing_detected`
- `signal_quality`

### Color calibration
```bash
# Shows HSV mask — do this if marker is not detected reliably
python pi_services/camera/camera_respiration_service.py \
  --calibrate-color --marker-color blue
```

---

## Service 3 — SVS audio prevention (MAX98357A + LRA)

Prevention vibration is driven by `AudioSVSController` via I2S audio to 4x MAX98357A amplifiers.
This is started automatically by the backend control loop when `SVS_AUDIO_ENABLED=true`.

### Manual self-test (5 seconds)
```bash
python pi_services/svs/audio_svs_controller.py 5
```

### Verify MAX98357A audio device
```bash
aplay -l
python3 -c "import sounddevice as sd; print(sd.query_devices())"
# Expected: MAX98357A appears as an output device at device index SVS_AUDIO_DEVICE_ID (default 1)
```

---

## Service 4 — Termination actuator (confirmed apnea, MAX98357A + VLV101040A LRA)

Termination is the reactive, fixed-frequency burst fired when apnea is
CONFIRMED (rule-based detection) — it is NOT SVS and does not run while SVS
prevention is active. It is driven by `TerminationActuatorController` via the
ALSA `aplay` CLI tool. This is started automatically by the backend control
loop when `TERMINATION_ENABLED=true`.

### List ALSA devices
```bash
aplay -l
```

### Manual self-test (plays a real burst — requires TERMINATION_ENABLED=true)
```bash
TERMINATION_ENABLED=true python -m pi_services.termination.termination_actuator_controller \
  --device plughw:2,0 --freq 250 --amp 0.15 --duration 4
```

If `TERMINATION_ENABLED` is not set to `true`, the CLI refuses to play and exits
with an error — this is intentional, to prevent accidental hardware activation.

---

## ADXL345 mattress vibration verification

The ADXL345 accelerometer (I2C bus 3, address 0x53) verifies that the SVS mattress is vibrating.

```bash
# First verify I2C detection:
i2cdetect -y 3
# Expected: 0x53 should appear in the grid

# Run the RMS test:
python pi_services/svs/adxl345_rms_test.py
```

Expected output (during SVS vibration):
```
RMS_Z instant:  0.1234 g  |  windowed (1.0s): 0.1180 g  |  dominant freq: 152.3 Hz
```

---

## systemd service setup

Create `/etc/systemd/system/neoguard-sensors.service`:
```ini
[Unit]
Description=NeoGuard Sensor Writer (MAX30102 + SHT31)
After=network.target

[Service]
User=pi
WorkingDirectory=/home/pi/neoguard-nicu-monitor
EnvironmentFile=/home/pi/neoguard-nicu-monitor/.env
ExecStart=/usr/bin/python3 sensor_writer_influx.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Create `/etc/systemd/system/neoguard-camera.service`:
```ini
[Unit]
Description=NeoGuard Camera Respiration Service
After=network.target

[Service]
User=pi
WorkingDirectory=/home/pi/neoguard-nicu-monitor
EnvironmentFile=/home/pi/neoguard-nicu-monitor/.env
ExecStart=/usr/bin/python3 pi_services/camera/camera_respiration_service.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Enable services:
```bash
sudo systemctl daemon-reload
sudo systemctl enable neoguard-sensors neoguard-camera
sudo systemctl start neoguard-sensors neoguard-camera
sudo systemctl status neoguard-sensors neoguard-camera
```

---

## Validation checklist

| Check | Command | Expected |
|-------|---------|----------|
| ADXL345 on I2C bus 3 | `i2cdetect -y 3` | `0x53` visible |
| MAX98357A audio device | `aplay -l` | I2S DAC listed as output device |
| Camera respiration writing | `curl http://localhost:8000/api/patients/baby_001/vitals` | `respiration_rate` populated from camera |
| Apnea detection window | `curl http://localhost:8000/api/patients/baby_001/apnea-detection/window` | `camera_data_available: true` |
| SVS audio self-test | `python pi_services/svs/audio_svs_controller.py 5` | No errors, vibration felt/heard |
| Termination self-test | `TERMINATION_ENABLED=true python -m pi_services.termination.termination_actuator_controller --device plughw:2,0 --freq 250 --amp 0.15 --duration 4` | No errors, short burst felt/heard |
| Camera JSON output | `camera_respiration_service.py --json-output` | `breathing_detected`, `mean_rr`, `max_pause_sec` in output |

---

## Committee Demo Mode (presentation without SSH)

To demonstrate the **real** apnea/sepsis models in front of a committee without
shortening the 7.5-min / 6-hour windows and without touching a terminal during the
discussion, enable Committee Demo Mode **before** the session in the Pi `.env`:

```env
DEPLOYMENT_ROLE=raspberry_pi
ENABLE_CONTROL_LOOP=true
ENABLE_SCENARIO_TESTING=true
DEMO_MODE_ENABLED=true
THRESHOLD_PROFILE=bench_23yo_servo
PREVENTION_ENABLED=true
```

Then drive everything from the dashboard's **Committee Demo Mode** panel:

1. Press **`Apnea + SVS Demo`** → wait one apnea interval (~60 s). The system loop runs
   the real apnea model on the seeded timeline; SVS starts **only** if it returns
   Medium/High through the normal prevention manager.
2. Press **`Sepsis Prediction Demo`** → wait one sepsis interval (~5 min). Sepsis is
   advisory only — **no actuator fires**.
3. Press **`Reset Demo Mode`** → returns to live sensor mode.

The seeded data is tagged `source=committee_demo` with a unique `timeline_id`, so it
never mixes with live sensor readings, thermal/humidity control, or live ML. The Pi's
sensor writer, camera service, and control loop keep running normally throughout.

Full details and the s1–s4 case descriptions: [`docs/committee_demo_mode.md`](committee_demo_mode.md).
