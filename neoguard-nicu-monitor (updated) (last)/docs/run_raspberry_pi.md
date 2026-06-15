# NeoGuard — Full Hardware Deployment on Raspberry Pi

This guide provides step-by-step instructions for deploying and running the complete NeoGuard NICU monitoring system on a Raspberry Pi with real hardware sensors, actuators, and the Arduino vibration controller.

---

## System Architecture Overview

```mermaid
graph TD
    subgraph "Raspberry Pi (Edge Node)"
        SHT31[SHT31 Temp/Humidity Sensor] --> |I2C Bus| SensorWriter[sensor_writer_influx.py]
        MAX30102[MAX30102 Pulse Oximeter] --> |I2C Bus| SensorWriter
        SensorWriter --> |HTTP Write| InfluxDB
        SensorWriter --> |HTTP POST| Backend

        Backend[FastAPI Backend + Control Loop] <--> |Read/Write| InfluxDB[(InfluxDB v2)]
        Backend --> |GPIO BCM 12| Heater[Heater Element]
        Backend --> |GPIO BCM 17| Fan[Extraction Fan]
        Backend --> |GPIO BCM 27| Humidifier[Humidifier Relay]
        Backend --> |GPIO BCM 23| Buzzer[Safety Buzzer]
        Backend --> |Serial USB| Arduino

        Arduino[Arduino Uno] --> |I2C via TCA9548A| Motors[DRV2605L Vibration Motors x5]
    end

    subgraph "Client Device (PC / Tablet)"
        Dashboard[React Web Dashboard] <--> |HTTP API| Backend
    end
```

---

## 1. Hardware Wiring

### 1.1 Sensor Bus Connections (I2C)

Both the SHT31 and MAX30102 share the same I2C bus. Connect them in parallel:

| Sensor Pin | Pi Header Pin Name | Physical Pin # | BCM # |
|:-----------|:-------------------|:--------------:|:-----:|
| **VDD / VCC** | 3.3V Power | Pin 1 | — |
| **GND** | Ground | Pin 9 | — |
| **SDA** | I2C SDA (Data) | Pin 3 | GPIO 2 |
| **SCL** | I2C SCL (Clock) | Pin 5 | GPIO 3 |

> **I2C Addresses**: SHT31 = `0x44`, MAX30102 = `0x57`

### 1.2 Actuator GPIO Connections (BCM Numbering)

| Actuator | BCM Pin | Physical Pin # | Notes |
|:---------|:-------:|:--------------:|:------|
| **Heater Element** | GPIO 12 | Pin 32 | Via relay/MOSFET driver |
| **Extraction Fan** | GPIO 17 | Pin 11 | Via relay/MOSFET driver |
| **Humidifier Relay** | GPIO 27 | Pin 13 | Relay input, not direct power |
| **Safety Buzzer** | GPIO 23 | Pin 16 | Active buzzer, direct or via transistor |

> [!WARNING]
> **Never connect inductive loads (heater, fan, humidifier) directly to Pi GPIO pins.** Use relay modules, MOSFETs (e.g. IRLZ44N), or Darlington arrays (e.g. ULN2003) as intermediate drivers. The Pi's GPIO pins can only source ~16 mA at 3.3V.

### 1.3 Arduino Vibration Controller (Serial/USB)

The Arduino Uno connects to the Pi via USB cable (typically detected as `/dev/ttyACM0`):

| Connection | Details |
|:-----------|:--------|
| **Pi USB Port** → **Arduino USB** | Standard USB-A to USB-B cable |
| **Arduino I2C** → **TCA9548A Multiplexer** | Channels 0–4 for DRV2605L motors |
| **Baud Rate** | 115200 |
| **Serial Protocol** | Text commands: `SVS_START`, `RESCUE_START`, `STOP_ALL`, `PING`, `STATUS` |

The Arduino firmware is located at:
```
Cognitive-Incubator/arduino/vibration_controller/vibration_controller.ino
```

Upload this sketch to the Arduino Uno using the Arduino IDE before connecting to the Pi.

---

## 2. Enabling I2C on the Raspberry Pi

```bash
# 1. Open the Raspberry Pi configuration tool
sudo raspi-config

# 2. Navigate to: Interface Options → I2C → Yes → OK
# 3. Reboot
sudo reboot
```

After reboot, verify both sensors are detected:
```bash
sudo apt-get install -y i2c-tools
i2cdetect -y 1
```

Expected output shows addresses `0x44` (SHT31) and `0x57` (MAX30102).

---

## 3. Install Dependencies

### 3.1 System Packages

```bash
sudo apt-get update
sudo apt-get install -y python3-pip python3-venv i2c-tools python3-dev git
```

### 3.2 Python Virtual Environment

```bash
cd ~/neoguard-nicu-monitor
python3 -m venv venv
source venv/bin/activate
pip install -U pip setuptools wheel
```

### 3.3 Install Python Packages

```bash
# Backend + ML dependencies
pip install -r requirements.txt

# Pi-specific hardware libraries (RPi.GPIO, smbus2, max30102, etc.)
pip install -r requirements_pi.txt
```

---

## 4. Setting Up InfluxDB

### Option A: InfluxDB Running on the Same Pi

```bash
# Download and install InfluxDB v2 for ARM
wget https://dl.influxdata.com/influxdb/releases/influxdb2-2.7.6_linux_arm64.tar.gz
tar xvfz influxdb2-2.7.6_linux_arm64.tar.gz
sudo cp influxdb2-2.7.6/usr/bin/influxd /usr/local/bin/

# Start InfluxDB
influxd &
```

Then open `http://<PI_IP>:8086` in your browser and complete the setup:
- **Organization**: `NeoGuard`
- **Bucket**: `sensor_data`
- Copy the generated API token

### Option B: InfluxDB Running on a Separate PC/Server

If InfluxDB is already running on your PC (e.g. `http://192.168.1.100:8086`), just note that IP address and token for the next step.

---

## 5. Configure Environment Variables

Create the `.env` file:

```bash
cp .env.example.pi .env
nano .env
```

Fill in all required variables:

```ini
# ---- InfluxDB Connection ----
INFLUX_URL=http://<INFLUXDB_IP_ADDRESS>:8086
INFLUX_TOKEN=YOUR_INFLUXDB_API_TOKEN
INFLUX_ORG=NeoGuard
INFLUX_BUCKET=sensor_data

# ---- Patient ----
PATIENT_ID=baby_01

# ---- Hardware Mode ----
# Set these to activate REAL GPIO and serial control
SIMULATION_MODE=false
GPIO_ENABLED=true

# ---- Arduino Serial ----
ARDUINO_SERIAL_ENABLED=true
ARDUINO_SERIAL_PORT=/dev/ttyACM0
ARDUINO_BAUD_RATE=115200
```

> [!IMPORTANT]
> - Replace `<INFLUXDB_IP_ADDRESS>` with the actual IP of the machine running InfluxDB (e.g. `192.168.1.100` or `localhost` if on the same Pi).
> - Replace `YOUR_INFLUXDB_API_TOKEN` with the real token copied from the InfluxDB UI.
> - `SIMULATION_MODE=false` and `GPIO_ENABLED=true` are **required** for real hardware control.
> - If the Arduino is not connected yet, set `ARDUINO_SERIAL_ENABLED=false`.

---

## 6. Running the System (Manual Start)

You need **three processes** running simultaneously. Open three SSH terminals or use `tmux`/`screen`:

### Terminal 1 — Sensor Telemetry Stream

Before running the sensor writer, configure the environment variables or pass command-line arguments:

```bash
export INFLUX_TOKEN="your_token_here"
export INFLUX_URL="https://influxdb.galalabot.app"
export INFLUX_ORG="NeoGuard"
export INFLUX_BUCKET="sensor_data"
export PATIENT_ID="baby_001"
export INCUBATOR_ID="incubator_01"
export BACKEND_URL="http://localhost:8000"
```

#### Running without live apnea forwarding:
If using I2C bus 3 (SDA = GPIO23 / physical pin 16 and SCL = GPIO24 / physical pin 18):
```bash
python sensor_writer_influx.py \
  --patient-id baby_001 \
  --incubator-id incubator_01 \
  --i2c-bus 3 \
  --write-interval 1.0
```

#### Running with live apnea detection forwarding:
```bash
python sensor_writer_influx.py \
  --patient-id baby_001 \
  --incubator-id incubator_01 \
  --i2c-bus 3 \
  --write-interval 1.0 \
  --backend-url http://localhost:8000 \
  --enable-apnea-detection-call
```

#### I2C Bus Overrides:
- **I2C Bus 3**: Physical pin 16 (GPIO23) SDA / physical pin 18 (GPIO24) SCL. Verify with:
  ```bash
  i2cdetect -y 3
  ```
- **I2C Bus 1 (Default Pi Pins)**: Physical pin 3 (GPIO2) SDA / physical pin 5 (GPIO3) SCL. To use this, run:
  ```bash
  python sensor_writer_influx.py --i2c-bus 1
  ```

This script:
- Reads SHT31 (temperature/humidity) and MAX30102 (HR/SpO₂) via I2C.
- Writes physiological vitals, environment, and system status to InfluxDB every configurable interval.
- Sends live readings to the backend's apnea detection API endpoint if enabled.

**Verify**: You should see periodic log output like:
```
[SENSOR] HR=142 bpm, SpO2=97%, Temp=36.8°C | Incubator: 34.2°C, 58% RH
```

### Terminal 2 — FastAPI Backend + Control Loop

```bash
cd ~/neoguard-nicu-monitor
source venv/bin/activate
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

This starts:
- The FastAPI REST API server (accessible from any device on the network)
- The background system control loop (runs every 3 seconds):
  - Thermal hysteresis control (heater + fan)
  - Humidity hysteresis control (humidifier relay)
  - Rule-based apnea detection → rescue vibration trigger
  - Scheduled ML predictions (apnea every 60s, sepsis every 300s)
  - InfluxDB event logging

**Verify**: Open `http://<PI_IP>:8000/docs` in a browser to see the Swagger API docs.

### Terminal 3 — React Dashboard (Development)

If you want to run the frontend directly on the Pi (optional — can also be accessed from a PC):

```bash
cd ~/neoguard-nicu-monitor/frontend
npm install
npm run dev -- --host 0.0.0.0
```

**Or serve the pre-built static files via the backend** (recommended for Pi):

```bash
cd ~/neoguard-nicu-monitor/frontend
npm run build
```

Then configure Nginx or serve the `dist/` folder statically.

**Access the dashboard**: Open `http://<PI_IP>:5173` (dev) or `http://<PI_IP>:8000` (if serving static) from any browser on the same network.

---

## 7. Using tmux (Recommended for SSH)

Instead of three terminals, use `tmux` to keep all processes running after disconnecting SSH:

```bash
# Install tmux
sudo apt-get install -y tmux

# Start a new session
tmux new -s neoguard

# Pane 1: Sensor writer
source venv/bin/activate && python sensor_writer_influx.py

# Split pane (Ctrl+B then %)
# Pane 2: Backend
source venv/bin/activate && python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000

# Split pane (Ctrl+B then ")
# Pane 3: Frontend (optional)
cd frontend && npm run dev -- --host 0.0.0.0

# Detach from tmux: Ctrl+B then D
# Re-attach later: tmux attach -t neoguard
```

---

## 8. Production Setup with systemd Services

For a production deployment that starts automatically on boot and recovers from crashes:

### 8.1 Sensor Telemetry Service

```bash
sudo nano /etc/systemd/system/neoguard-sensor.service
```

```ini
[Unit]
Description=NeoGuard NICU Sensor Telemetry Daemon
After=network.target influxdb.service

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/neoguard-nicu-monitor
ExecStart=/home/pi/neoguard-nicu-monitor/venv/bin/python sensor_writer_influx.py
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

### 8.2 Backend API + Control Loop Service

```bash
sudo nano /etc/systemd/system/neoguard-backend.service
```

```ini
[Unit]
Description=NeoGuard FastAPI Backend & Control Loop
After=network.target influxdb.service neoguard-sensor.service

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/neoguard-nicu-monitor
ExecStart=/home/pi/neoguard-nicu-monitor/venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

### 8.3 Enable and Start Services

```bash
sudo systemctl daemon-reload

# Enable auto-start on boot
sudo systemctl enable neoguard-sensor.service
sudo systemctl enable neoguard-backend.service

# Start now
sudo systemctl start neoguard-sensor.service
sudo systemctl start neoguard-backend.service
```

### 8.4 Check Service Status

```bash
sudo systemctl status neoguard-sensor.service
sudo systemctl status neoguard-backend.service

# View live logs
sudo journalctl -u neoguard-backend -f -n 50
sudo journalctl -u neoguard-sensor -f -n 50
```

---

## 9. Verifying the System is Working

### 9.1 Check Sensor Data in InfluxDB

Open the InfluxDB UI (`http://<INFLUXDB_IP>:8086`) and run a query:

```flux
from(bucket: "sensor_data")
  |> range(start: -5m)
  |> filter(fn: (r) => r._measurement == "sensor_data" or r._measurement == "physiological_vitals")
```

You should see new data points arriving every 5 seconds.

### 9.2 Check Backend Health

```bash
curl http://localhost:8000/api/health
```

Expected: `{"status": "ok", ...}`

### 9.3 Check System Status

```bash
curl http://localhost:8000/api/system/status | python3 -m json.tool
```

This returns the current state of all subsystems:
- `prevention` — SVS/Rescue vibration state machine
- `detection` — Latest apnea detection classification
- `thermal` — Heater/fan status
- `humidity` — Humidifier status
- `actuators` — Physical GPIO pin states
- `simulation_overrides` — Should all be `null` in hardware mode

### 9.4 Check ML Predictions

```bash
curl -X POST "http://localhost:8000/api/patients/baby_01/predictions/run" \
  -H "Content-Type: application/json" \
  -d '{"models": ["apnea", "sepsis"]}'
```

### 9.5 Check Actuator GPIO State

```bash
curl http://localhost:8000/api/system/status | python3 -c "
import sys, json
d = json.load(sys.stdin)
print('Actuators:', json.dumps(d.get('actuators', {}), indent=2))
"
```

### 9.6 Check Arduino Connection

If the Arduino vibration controller is connected:

```bash
curl http://localhost:8000/api/system/status | python3 -c "
import sys, json
d = json.load(sys.stdin)
prev = d.get('prevention', {})
print('Prevention State:', prev.get('prevention_state'))
print('SVS Active:', prev.get('svs_active'))
print('Rescue Active:', prev.get('rescue_active'))
"
```

---

## 10. Control Flow Summary

Once all services are running, the system operates automatically:

```
┌─────────────────────────────────────────────────────────────────┐
│                    SYSTEM CONTROL LOOP (every 3s)               │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  1. READ sensors from InfluxDB (or simulation overrides)        │
│     └─ Temperature, Humidity, HR, SpO₂, Respiration Rate        │
│                                                                 │
│  2. RUN live apnea detection (rule-based v3)                    │
│     └─ Classifies: no_apnea → warning → apnea_event → critical │
│     └─ Outputs: rescue_action_requested, is_actionable          │
│     └─ Persists non-normal events to InfluxDB                   │
│                                                                 │
│  3. TRIGGER rescue vibration if detection says so               │
│     └─ Stops any active SVS session (priority override)         │
│     └─ Starts rescue motor for 20 seconds                       │
│     └─ Enters EMERGENCY_STOPPED after rescue completes          │
│                                                                 │
│  4. RUN ML predictions on schedule                              │
│     ├─ Apnea prediction every 60s (7.5-min feature window)      │
│     │   └─ If HIGH/MEDIUM risk → Start SVS vibration (10 min)   │
│     └─ Sepsis prediction every 300s (6-hour feature window)     │
│         └─ Advisory only (no physical actuator)                  │
│                                                                 │
│  5. CONTROL thermal system (hysteresis)                         │
│     └─ Heater ON below 36.2°C, OFF above 36.7°C                │
│     └─ Fan runs during heating + 30s post-heater cooldown       │
│     └─ Buzzer sounds on Warning/Critical temperatures           │
│                                                                 │
│  6. CONTROL humidity system (hysteresis)                        │
│     └─ Humidifier ON below 40%, OFF above 60%                   │
│                                                                 │
│  7. LOG all state transitions to InfluxDB                       │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 11. Troubleshooting

| Problem | Solution |
|:--------|:---------|
| `i2cdetect` shows no devices | Check wiring (SDA/SCL), verify I2C is enabled in `raspi-config` |
| `Permission denied: /dev/ttyACM0` | Add user to dialout group: `sudo usermod -aG dialout pi` then reboot |
| Heater/fan not responding | Verify `SIMULATION_MODE=false` and `GPIO_ENABLED=true` in `.env` |
| Arduino not responding | Check USB cable, verify sketch uploaded, check `/dev/ttyACM0` exists |
| InfluxDB connection refused | Verify InfluxDB is running and `INFLUX_URL` is correct |
| ML predictions return errors | Need ≥7.5 min of sensor data in InfluxDB for apnea, ≥6 hours for sepsis |
| Dashboard shows "No data" | Expected when sensors are newly connected — wait for data to accumulate |
| Backend crashes on startup | Check `.env` file syntax, verify all required packages are installed |

---

## 12. Environment Variable Reference

All variables can be set in `.env` or as system environment variables:

| Variable | Default | Description |
|:---------|:--------|:------------|
| `INFLUX_URL` | `http://localhost:8086` | InfluxDB server URL |
| `INFLUX_TOKEN` | — | InfluxDB API token (required) |
| `INFLUX_ORG` | `NeoGuard` | InfluxDB organization name |
| `INFLUX_BUCKET` | `sensor_data` | InfluxDB bucket name |
| `PATIENT_ID` | `baby_01` | Active patient identifier |
| `SIMULATION_MODE` | `true` | Set to `false` for real GPIO hardware |
| `GPIO_ENABLED` | `false` | Set to `true` to activate GPIO pins |
| `ARDUINO_SERIAL_ENABLED` | `false` | Set to `true` to enable Arduino serial |
| `ARDUINO_SERIAL_PORT` | `/dev/ttyACM0` | Arduino serial device path |
| `ARDUINO_BAUD_RATE` | `115200` | Arduino serial baud rate |
| `GPIO_PIN_HEATER` | `12` | BCM pin for heater relay |
| `GPIO_PIN_FAN` | `17` | BCM pin for extraction fan |
| `GPIO_PIN_HUMIDIFIER` | `27` | BCM pin for humidifier relay |
| `GPIO_PIN_BUZZER` | `23` | BCM pin for safety buzzer |
| `PREVENTION_ENABLED` | `true` | Master switch for SVS vibration system |
| `PREVENTION_SESSION_DURATION_SEC` | `600` | SVS session length (10 min) |
| `PREVENTION_COOLDOWN_SEC` | `300` | SVS cooldown period (5 min) |
| `RESCUE_VIBRATION_DURATION_SEC` | `20` | Rescue vibration burst length |
| `APNEA_PREDICTION_INTERVAL_SEC` | `60` | How often apnea ML runs |
| `SEPSIS_PREDICTION_INTERVAL_SEC` | `300` | How often sepsis ML runs |
