# NeoGuard Integration - Raspberry Pi Edge Node Deployment Guide

This guide walks you through setting up a physical Raspberry Pi edge node equipped with SHT31 (ambient incubator temperature/humidity) and MAX30102 (physiological heart rate / SpO2) sensors to write live telemetry directly to InfluxDB.

---

## Hardware Architecture

```mermaid
graph TD
    SHT31[SHT31 Temperature/Humidity] --> |I2C bus| Pi[Raspberry Pi 3/4/5]
    MAX30102[MAX30102 Pulse Oximeter] --> |I2C bus| Pi
    Pi --> |WiFi / LAN network| InfluxDB[(InfluxDB Server / PC)]
```

---

Both sensors communicate over the standard **I2C Bus** on the Raspberry Pi's GPIO header. Connect both SHT31 and MAX30102 in parallel to the same physical pins:

### Sensor Bus Connections:

| Sensor Pin | Pi Header Pin Name | Physical Pin Number |
| :--- | :--- | :--- |
| **VDD / VCC** | 3.3V Power | Pin 1 |
| **GND** | Ground | Pin 9 |
| **SDA** | I2C SDA (Data) | Pin 3 |
| **SCL** | I2C SCL (Clock) | Pin 5 |

### Physical Actuator Control Connections:

Actuators are connected to standard digital output pins on the Pi (using **BCM numbering**):

| Actuator Device | Pi Pin Name (BCM) | Physical Pin Number |
| :--- | :--- | :--- |
| **Mattress Vibrator** | GPIO 17 | Pin 11 |
| **Heater Element** | GPIO 27 | Pin 13 |
| **Extraction Fan** | GPIO 22 | Pin 15 |
| **Safety Buzzer Alarm** | GPIO 23 | Pin 16 |

*Note: Ensure all actuators are wired using appropriate level shifters, transistors, or relay driver circuits (e.g. ULN2003 or MOSFETs) since the Pi's internal GPIO logic pins cannot drive inductive high-current loads directly.*

---

## 2. Enabling I2C on the Raspberry Pi

Before reading any sensors, you must enable the Pi's internal I2C peripheral:
1. Open the Raspberry Pi Configuration interface:
   ```bash
   sudo raspi-config
   ```
2. Navigate to **Interface Options** (or **Interfacing Options**).
3. Select **I2C** and choose **Yes** to enable.
4. Reboot the Pi:
   ```bash
   sudo reboot
   ```
5. After rebooting, verify both sensors are detected on the bus:
   ```bash
   sudo apt-get install -y i2c-tools
   i2cdetect -y 1
   ```
   *Note: SHT31 usually appears at address `0x44` and MAX30102 at `0x57`.*

---

## 3. Environment Installation

Install standard system libraries and dependencies required by Python's hardware packages:
```bash
sudo apt-get update
sudo apt-get install -y python3-pip python3-venv i2c-tools python3-dev
```

Create a dedicated virtual environment to prevent package collisions:
```bash
cd neoguard-nicu-monitor
python3 -m venv venv
source venv/bin/activate
pip install -U pip setuptools wheel
```

Install the specific Pi libraries:
```bash
pip install -r requirements_pi.txt
```

---

## 4. Configuring Environment Variables

1. Create a `.env` file on the Raspberry Pi:
   ```bash
   cp .env.example.pi .env
   ```
2. Open `.env` and fill in the details. If your InfluxDB database is running on a local PC, set the IP address accordingly:
   ```ini
   INFLUX_URL=http://<YOUR_PC_IP_ADDRESS>:8086
   INFLUX_TOKEN=YOUR_COPIED_INFLUXDB_TOKEN
   INFLUX_ORG=NeoGuard
   INFLUX_BUCKET=sensor_data
   PATIENT_ID=baby_01

   # To activate physical GPIO actuator feedback controls:
   SIMULATION_MODE=False
   GPIO_ENABLED=True
   ```

---

## 5. Testing and Running the Telemetry Stream

Run the sensor streaming script:
```bash
python sensor_writer_influx.py
```
This script will:
- Initialize SHT31 and MAX30102.
- Perform optical filtering/estimations for SpO2 and Heart Rate.
- Stream measurements to the designated InfluxDB bucket every 5 seconds.

---

## 6. Configuring as a Persistent systemd Service

To ensure the telemetry script runs automatically on boot and recovers from power failures, register it as a system service:

1. Create a service file:
   ```bash
   sudo nano /etc/systemd/system/neoguard-sensor.service
   ```
2. Paste the following configuration (replace `/home/pi` with your actual username and path):
   ```ini
   [Unit]
   Description=NeoGuard NICU Sensor Telemetry Daemon
   After=network.target

   [Service]
   Type=simple
   User=pi
   WorkingDirectory=/home/pi/neoguard-nicu-monitor
   ExecStart=/home/pi/neoguard-nicu-monitor/venv/bin/python sensor_writer_influx.py
   Restart=on-failure
   RestartSec=5

   [Install]
   WantedBy=multi-user.target
   ```
3. Enable and start the service:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable neoguard-sensor.service
   sudo systemctl start neoguard-sensor.service
   ```
4. Check service status:
   ```bash
   sudo systemctl status neoguard-sensor.service
   ```
