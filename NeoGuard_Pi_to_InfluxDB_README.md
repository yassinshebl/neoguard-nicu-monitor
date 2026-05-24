# NeoGuard Raspberry Pi Sensor Integration to InfluxDB

## 1. Purpose

This README documents the complete Raspberry Pi sensor-ingestion workflow for the NeoGuard NICU monitoring project.

The goal of this part is to take real sensor readings from:

- **MAX30102** pulse oximeter module for Heart Rate and SpO2
- **Outdoor SHT31** temperature/humidity sensor

and send them from the Raspberry Pi 5 to the **InfluxDB database running on a Windows laptop inside Docker**.

The final data flow is:

```text
MAX30102 + SHT31
        ↓
Raspberry Pi 5 Python sensor scripts
        ↓
InfluxDB on Windows laptop Docker container
        ↓
Flask backend api_server.py
        ↓
React/TypeScript frontend dashboard
```

---

## 2. Final Raspberry Pi Folder Structure

Recommended folder on the Raspberry Pi:

```text
~/nicu_sensor_pi/
├── read_sensors_backend_format.py
├── sensor_writer_influx.py
├── requirements_pi.txt
└── .env
```

### File roles

| File | Purpose |
|---|---|
| `read_sensors_backend_format.py` | Reads MAX30102 and SHT31, then prints backend-compatible dictionaries for testing. |
| `sensor_writer_influx.py` | Reads the same sensors and writes the readings to InfluxDB. |
| `requirements_pi.txt` | Python dependencies needed on the Raspberry Pi. |
| `.env` | Private connection settings for InfluxDB URL, token, org, bucket, and patient ID. |

> Important: keep `.env` private and do not upload it to GitHub, reports, or public repositories.

---

## 3. Hardware Used

### 3.1 Raspberry Pi

- Raspberry Pi 5
- I2C enabled
- Python virtual environment used: `~/sensor_env`

### 3.2 Sensors

#### MAX30102 pulse oximeter module

The module used is the purple MAX30102 board bought from RAM Electronics. It communicates over I2C and was handled using direct `smbus2` register access instead of relying on an unavailable `max30102` PyPI package.

Expected I2C address:

```text
0x57
```

#### Outdoor SHT31 temperature/humidity sensor

Wire colors used:

| SHT31 wire | Raspberry Pi connection |
|---|---|
| Red | 3.3V / VCC |
| Black | GND |
| Thick black | GND |
| Green | SCL / GPIO 3 |
| Yellow | SDA / GPIO 2 |

Expected I2C address:

```text
0x44 or 0x45
```

---

## 4. Raspberry Pi Setup

### 4.1 Enable I2C

Run:

```bash
sudo raspi-config
```

Then enable:

```text
Interface Options -> I2C -> Enable
```

Reboot:

```bash
sudo reboot
```

### 4.2 Check I2C devices

Install I2C tools if needed:

```bash
sudo apt update
sudo apt install -y i2c-tools
```

Run:

```bash
i2cdetect -y 1
```

Expected detected addresses:

| Address | Sensor |
|---|---|
| `0x57` | MAX30102 |
| `0x44` or `0x45` | SHT31 |

---

## 5. Python Environment

### 5.1 Create and activate virtual environment

```bash
python3 -m venv ~/sensor_env
source ~/sensor_env/bin/activate
```

When active, the terminal should show:

```text
(sensor_env)
```

### 5.2 Install dependencies

Inside `~/nicu_sensor_pi/`:

```bash
pip install -r requirements_pi.txt
```

Final `requirements_pi.txt`:

```txt
influxdb-client>=1.30.0
python-dotenv>=1.0.0
adafruit-blinka
adafruit-circuitpython-sht31d
smbus2
numpy
```

Why these packages are needed:

| Package | Why it is used |
|---|---|
| `influxdb-client` | Writes sensor points into InfluxDB. |
| `python-dotenv` | Loads private settings from `.env`. |
| `adafruit-blinka` | Enables CircuitPython-style libraries on Raspberry Pi. |
| `adafruit-circuitpython-sht31d` | Reads the SHT31 temperature/humidity sensor. |
| `smbus2` | Direct I2C communication with MAX30102. |
| `numpy` | Signal processing, averaging, standard deviation, and HR/SpO2 calculations. |

---

## 6. Sensor Reading Script

### 6.1 File

```text
read_sensors_backend_format.py
```

This file is the sensor testing script. It does not write to InfluxDB. It only prints values in the same format expected by the backend/database.

### 6.2 SHT31 logic

The SHT31 is initialized using:

```python
i2c = busio.I2C(board.SCL, board.SDA)
sht31 = adafruit_sht31d.SHT31D(i2c)
```

The reading function returns:

```python
temperature = float(sht31.temperature)
humidity = float(sht31.relative_humidity)
```

### 6.3 MAX30102 logic

The MAX30102 is controlled through direct I2C register access:

- I2C address: `0x57`
- Mode: SpO2 mode using Red + IR LEDs
- FIFO sample read: 6 bytes per sample
  - 3 bytes Red
  - 3 bytes IR

Important registers used:

| Register | Purpose |
|---|---|
| `0x09` | Mode configuration and reset |
| `0x08` | FIFO configuration |
| `0x0A` | SpO2 configuration |
| `0x0C` | Red LED amplitude |
| `0x0D` | IR LED amplitude |
| `0x04`, `0x05`, `0x06` | FIFO pointer clearing |
| `0x07` | FIFO data register |

### 6.4 Real sample rate calculation

The script does not assume the sensor is exactly 100 Hz. Instead, it measures the real sampling rate:

```python
elapsed_time = time.time() - start_time
actual_sample_rate = sample_count / elapsed_time
```

This matters because the Raspberry Pi and I2C read delays make the practical sample rate slightly lower than the theoretical setting. During testing, the rate was around 91 Hz.

---

## 7. Heart Rate and SpO2 Estimation

### 7.1 Heart rate estimation

Heart rate is estimated from the IR signal using simple prototype peak detection:

1. Convert readings into a NumPy array.
2. Remove the DC baseline by subtracting the mean.
3. Reject weak signals if the signal range is too small.
4. Reject saturated or unrealistic IR averages.
5. Detect peaks above a threshold based on standard deviation.
6. Enforce minimum distance between peaks.
7. Convert average beat interval into BPM.
8. Reject unrealistic BPM values.

Core idea:

```text
Heart Rate = 60 / average beat interval
```

Validation limits:

| Check | Purpose |
|---|---|
| `len(ir) < 150` | Reject too-short windows. |
| `signal_range < 2000` | Reject weak/no-finger contact. |
| `mean(ir) < 30000 or > 220000` | Reject missing/saturated optical signal. |
| HR `<45` or `>180` | Reject unrealistic prototype values. |

### 7.2 SpO2 estimation

SpO2 is estimated using a simple Red/IR ratio approach:

```text
ratio = (red_ac / red_dc) / (ir_ac / ir_dc)
SpO2 = 110 - 25 * ratio
```

Validation limits:

| Check | Purpose |
|---|---|
| Red/IR DC `<30000` | Reject missing finger/poor contact. |
| Red/IR DC `>220000` | Reject saturated signal. |
| Red/IR AC `<100` | Reject weak pulse waveform. |
| ratio `<=0 or >2` | Reject invalid optical ratio. |
| SpO2 `<85 or >100` | Reject unrealistic prototype SpO2. |

> Important: this HR/SpO2 logic is for prototype display and project integration testing only. It is not medical-grade.

---

## 8. Stabilization and Noise Handling

MAX30102 readings are sensitive to finger pressure, finger movement, ambient light, and changing finger position. The final code adds multiple safety layers.

### 8.1 Ratio-based finger/contact change detection

The script compares the current IR mean to the previous IR mean:

```python
change_ratio = abs(current_ir_mean - last_ir_mean) / last_ir_mean
if change_ratio > 0.08:
    finger_changed = True
```

Meaning:

| Rule | Meaning |
|---|---|
| IR mean changes by more than 8% | Finger/contact probably changed. |
| Finger changed | Reset old HR/SpO2 and wait again. |

This prevents old HR values from being carried forward after the finger is moved.

### 8.2 Stabilizing state

After startup or finger movement, the code waits for 3 stable loops before accepting HR/SpO2:

```python
if stabilizing_count < 3:
    heart_rate = None
    spo2 = None
    hr_state = "Stabilizing"
    spo2_state = "Stabilizing"
```

This creates a clear state model:

| State | Meaning |
|---|---|
| `Stabilizing` | Signal is settling after startup or finger movement. |
| `Active` | Valid reading accepted. |
| `Error` | Reading is invalid for too many cycles. |

### 8.3 Jump rejection

The script rejects sudden unrealistic changes:

```python
if abs(heart_rate - last_valid_hr) > 25:
    heart_rate = None

if abs(spo2 - last_valid_spo2) > 5:
    spo2 = None
```

Meaning:

| Signal | Jump threshold |
|---|---|
| Heart Rate | More than 25 bpm from last valid HR |
| SpO2 | More than 5 percentage points from last valid SpO2 |

### 8.4 Last-valid smoothing

If HR or SpO2 fails briefly, the script keeps the last valid value for up to 3 cycles. After that, it marks the sensor as `Error`.

This is useful for dashboard stability:

| Situation | Output behavior |
|---|---|
| New valid reading | Use it and mark `Active`. |
| Short failed reading | Keep last valid value and stay `Active`. |
| Repeated failed readings | Use `None` in test script, or `-1.0` in InfluxDB writer, and mark `Error`. |

---

## 9. Backend-Compatible Data Format

The sensor test script produces dictionaries like:

```python
{
    "measurement": "sensor_data",
    "sensor_id": "sensor_hr_01",
    "patient_id": "baby_001",
    "sensor_type": "Heart Rate",
    "reading": 106.2,
    "unit": "bpm",
    "sensor_state": "Active",
    "timestamp": "2026-05-23T18:03:48+00:00"
}
```

The three vital sensor records are:

| Sensor ID | Sensor Type | Unit | Measurement |
|---|---|---|---|
| `sensor_hr_01` | `Heart Rate` | `bpm` | `sensor_data` |
| `sensor_spo2_01` | `SpO2` | `%` | `sensor_data` |
| `sensor_temp_01` | `Temperature` | `deg C` | `sensor_data` |

The exact `sensor_type` names are important because the backend checks for:

```text
Heart Rate
SpO2
Temperature
```

Humidity is not written to `sensor_data`. It is written to the `incubator` measurement because it describes the incubator/environment.

---

## 10. InfluxDB Writer Script

### 10.1 File

```text
sensor_writer_influx.py
```

This script imports the sensor-reading functions from `read_sensors_backend_format.py`, reads the physical sensors, applies the same stabilization logic, and writes the results to InfluxDB.

### 10.2 Environment variables

The script reads connection settings from `.env`:

```python
load_dotenv()

INFLUX_URL = os.getenv("INFLUX_URL")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN")
INFLUX_ORG = os.getenv("INFLUX_ORG", "incubator")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "neonatal_icu_db")
PATIENT_ID = os.getenv("PATIENT_ID", "baby_001")
```

Example `.env` on Raspberry Pi:

```env
INFLUX_URL=http://192.168.1.7:8086
INFLUX_TOKEN=YOUR_INFLUXDB_TOKEN_HERE
INFLUX_ORG=incubator
INFLUX_BUCKET=neonatal_icu_db
PATIENT_ID=baby_001
```

> Do not use `localhost` on the Raspberry Pi when InfluxDB is running on the Windows laptop. On the Raspberry Pi, `localhost` means the Pi itself, not the laptop.

### 10.3 Writing `sensor_data`

The writer creates `Point("sensor_data")` records:

```python
Point("sensor_data")
    .tag("sensor_id", sensor_id)
    .tag("patient_id", PATIENT_ID)
    .field("sensor_type", sensor_type)
    .field("reading", safe_reading)
    .field("unit", unit)
    .field("sensor_state", sensor_state)
    .time(datetime.now(timezone.utc))
```

### 10.4 Handling invalid readings

InfluxDB fields cannot be `None`, so invalid readings are written as:

```python
safe_reading = float(reading) if reading is not None else -1.0
```

The meaning is stored in `sensor_state`:

| Reading | sensor_state | Meaning |
|---|---|---|
| Valid number | `Active` | Reading is usable. |
| `-1.0` | `Stabilizing` | Sensor is settling. |
| `-1.0` | `Error` | Reading is invalid. |

### 10.5 Writing incubator environment data

The SHT31 humidity and environment temperature are also written to the `incubator` measurement:

```python
Point("incubator")
    .tag("incubator_id", "inc_A")
    .field("status", "Active")
    .field("temperature", float(temperature))
    .field("humidity", float(humidity))
    .field("oxygen_level", 21.0)
    .field("patient_id", PATIENT_ID)
    .field("user_id", "doc_001")
```

Oxygen is fixed to `21.0` until an oxygen sensor is added.

---

## 11. Windows Laptop and InfluxDB Setup

InfluxDB runs on the Windows laptop in Docker.

Example expected database settings:

| Setting | Value |
|---|---|
| Laptop IP | `192.168.1.7` |
| InfluxDB port | `8086` |
| Organization | `incubator` |
| Bucket | `neonatal_icu_db` |
| Patient ID | `baby_001` |

### 11.1 Test InfluxDB from Windows

On Windows:

```powershell
curl.exe http://localhost:8086/health
curl.exe http://192.168.1.7:8086/health
```

Expected status:

```json
{"name":"influxdb", "message":"ready for queries and writes", "status":"pass"}
```

### 11.2 Test InfluxDB from Raspberry Pi

On the Raspberry Pi:

```bash
curl http://192.168.1.7:8086/health
```

This must work before running `sensor_writer_influx.py`.

### 11.3 Firewall issue encountered and solved

During testing, Raspberry Pi could not connect to the laptop:

```text
curl: (7) Failed to connect to 192.168.1.7 port 8086
```

The cause was Windows Firewall blocking inbound access. Disabling the firewall temporarily proved the issue because this then worked:

```bash
curl http://192.168.1.7:8086/health
```

Permanent solution: allow inbound TCP port `8086` on the private network.

Run on Windows Command Prompt as Administrator:

```cmd
netsh advfirewall firewall add rule name="Allow InfluxDB 8086 Private" dir=in action=allow protocol=TCP localport=8086 profile=private
```

Also confirm Docker exposes the port as:

```text
0.0.0.0:8086->8086/tcp
[::]:8086->8086/tcp
```

---

## 12. Running the Final Pipeline

### 12.1 Start InfluxDB on Windows

Open Docker Desktop and make sure the InfluxDB container is running.

Check:

```powershell
docker ps
```

### 12.2 Test connection from Raspberry Pi

```bash
curl http://192.168.1.7:8086/health
```

### 12.3 Activate Raspberry Pi virtual environment

```bash
source ~/sensor_env/bin/activate
```

### 12.4 Run the writer

```bash
cd ~/nicu_sensor_pi
python sensor_writer_influx.py
```

Expected terminal output:

```text
Starting Raspberry Pi -> InfluxDB sensor writer...
InfluxDB URL: http://192.168.1.7:8086
Org: incubator
Bucket: neonatal_icu_db
Patient ID: baby_001

HR          : 106.2 bpm | Active
SpO2        : 98.0% | Active
Temperature : 26.10 deg C
Humidity    : 54.00%
Sample rate : 91.2 Hz
Written to InfluxDB.
```

---

## 13. Verifying Data in InfluxDB

Open on Windows:

```text
http://localhost:8086
```

Go to:

```text
Data Explorer -> neonatal_icu_db
```

Check these measurements:

| Measurement | Expected data |
|---|---|
| `sensor_data` | Heart Rate, SpO2, Temperature readings |
| `incubator` | Temperature, humidity, oxygen level |

### Example Flux query for latest sensor data

```flux
from(bucket: "neonatal_icu_db")
  |> range(start: -10m)
  |> filter(fn: (r) => r._measurement == "sensor_data")
  |> filter(fn: (r) => r.patient_id == "baby_001")
  |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
  |> sort(columns: ["_time"], desc: true)
  |> limit(n: 20)
```

### Example Flux query for incubator data

```flux
from(bucket: "neonatal_icu_db")
  |> range(start: -10m)
  |> filter(fn: (r) => r._measurement == "incubator")
  |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
  |> sort(columns: ["_time"], desc: true)
  |> limit(n: 20)
```

---

## 14. Integration with Backend and Frontend

After the Raspberry Pi writes data to InfluxDB, the existing backend should read it using the same database structure.

The backend already expects latest sensor records using these fields:

| Field | Meaning |
|---|---|
| `sensor_id` | Sensor identifier |
| `patient_id` | Baby/patient ID |
| `sensor_type` | Heart Rate, SpO2, Temperature |
| `reading` | Numeric value |
| `unit` | bpm, %, deg C |
| `sensor_state` | Active, Stabilizing, Error |

The full application flow becomes:

```text
Pi sensor_writer_influx.py
        ↓ writes Point("sensor_data") and Point("incubator")
InfluxDB neonatal_icu_db
        ↓ read by Flask api_server.py
/api/patients
        ↓ used by React/TypeScript frontend
NeoGuard dashboard
```

---

## 15. Troubleshooting

### Problem: `pip install max30102` failed

Cause: the `max30102` package was not available for the Raspberry Pi Python environment.

Solution: use direct I2C control with `smbus2`. This is why `MAX30102Reader` was implemented manually.

### Problem: Raspberry Pi cannot curl InfluxDB

Error:

```text
curl: (7) Failed to connect to 192.168.1.7 port 8086
```

Checks:

1. Is InfluxDB running on Windows?
2. Does `curl.exe http://localhost:8086/health` work on Windows?
3. Does `curl.exe http://192.168.1.7:8086/health` work on Windows?
4. Does Docker show `0.0.0.0:8086->8086/tcp`?
5. Is Windows Wi-Fi set to Private?
6. Is Windows Firewall allowing inbound TCP 8086?

### Problem: Heart Rate shows `None` or `Error`

This usually means:

- Finger moved
- Finger pressure changed
- Poor optical contact
- Signal still stabilizing
- Peak detection could not find clean heartbeats

This is expected sometimes. The code handles this using:

- `Stabilizing` state
- 8% IR contact-change detection
- Last-valid smoothing
- 25 bpm jump rejection
- Error state after repeated failures

### Problem: SpO2 becomes `85.4` or `None`

This can happen due to movement or unstable Red/IR ratio. The SpO2 formula is prototype-level only. It is acceptable for dashboard integration testing, but not for clinical validation.

### Problem: InfluxDB cannot store `None`

InfluxDB fields cannot be `None`. The writer uses `-1.0` for invalid readings and relies on `sensor_state` to explain whether the value is `Error` or `Stabilizing`.

---

## 16. Security Notes

- Do not commit `.env` to GitHub.
- Do not paste real InfluxDB tokens into public reports.
- Rotate the token before final demo or deployment if it was shared during testing.
- Use environment variables instead of hardcoding tokens.
- Keep Windows Firewall enabled and only allow the required private-network port.

---

## 17. Current Status

Completed:

- Raspberry Pi reads SHT31 temperature and humidity.
- Raspberry Pi reads MAX30102 Red/IR raw signals.
- Prototype HR and SpO2 estimates are generated.
- Real sample rate is measured.
- Finger/contact movement is detected using IR mean ratio.
- Stabilization, smoothing, and jump rejection are implemented.
- Readings are converted to backend-compatible `sensor_data` format.
- Raspberry Pi can reach InfluxDB on Windows after firewall configuration.
- Final writer script writes `sensor_data` and `incubator` points to InfluxDB.

Next recommended steps:

1. Confirm records appear in InfluxDB Data Explorer.
2. Run Flask backend and check `/api/patients`.
3. Run the frontend and verify the dashboard updates.
4. Later, replace prototype HR/SpO2 calculations with a more validated algorithm or library if required.
5. Add radar/respiration data and apnea/sepsis decision logic.

---

## 18. Important Disclaimer

This implementation is for an educational graduation project MVP. The MAX30102 HR/SpO2 calculations in this script are prototype-level and are not medical-grade. They are suitable for validating the data pipeline from Raspberry Pi to InfluxDB and the NeoGuard dashboard, but they must not be used for clinical decisions.
