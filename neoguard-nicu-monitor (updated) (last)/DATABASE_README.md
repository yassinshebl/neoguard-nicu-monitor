# 🗄️ NeoGuard Database Documentation

**InfluxDB Time-Series Database Architecture for NICU Monitoring**

[![InfluxDB](https://img.shields.io/badge/InfluxDB-2.x-22ADF6?style=flat-square&logo=influxdb)](https://www.influxdata.com/)
[![Flux](https://img.shields.io/badge/Query-Flux-5C6BC0?style=flat-square)](https://docs.influxdata.com/flux/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=flat-square&logo=docker)](https://www.docker.com/)

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Why InfluxDB?](#-why-influxdb)
- [Database Configuration](#-database-configuration)
- [Entity-Relationship Model](#-entity-relationship-model)
- [Measurements Schema](#-measurements-schema)
- [Setup Guide](#-setup-guide)
- [Initialization Script](#-initialization-script)
- [Flux Query Examples](#-flux-query-examples)
- [Data Access Layer](#-data-access-layer)

---

## 🔬 Overview

NeoGuard uses **InfluxDB 2.x**, a high-performance time-series database optimized for storing and querying timestamped medical data. This architecture enables:

- ⏱️ **Real-time vital sign tracking** with millisecond precision
- 📊 **Historical trend analysis** for patient monitoring
- ⚡ **High-throughput ingestion** for continuous sensor streams
- 🔍 **Efficient time-range queries** for clinical insights

### Database Specifications

| Property | Value |
|----------|-------|
| **Database Type** | Time-Series (InfluxDB 2.x) |
| **Organization** | `incubator` |
| **Bucket** | `neonatal_icu_db` |
| **Retention Policy** | 30 days (configurable) |
| **Query Language** | Flux |
| **Port** | 8086 |

---

## 🎯 Why InfluxDB?

InfluxDB was chosen for the NeoGuard system due to its specific advantages for medical IoT applications:

| Feature | Benefit for NICU Monitoring |
|---------|----------------------------|
| **Time-Series Optimized** | Native support for timestamped vital readings |
| **High Write Throughput** | Handles continuous sensor data streams |
| **Efficient Compression** | Reduces storage costs for large datasets |
| **Downsampling** | Aggregates historical data for trend analysis |
| **Tags vs Fields** | Efficient indexing for patient/sensor lookups |
| **Flux Language** | Powerful transformations for medical calculations |

---

## ⚙️ Database Configuration

### Connection Parameters

```python
# Configuration constants (from api_server.py & init_db.py)
url = "http://localhost:8086"
token = "your-influxdb-token"  # Generated in InfluxDB UI
org = "incubator"
bucket = "neonatal_icu_db"
```

### Docker Deployment

```bash
# Run InfluxDB in Docker
docker run -d \
  --name influxdb \
  -p 8086:8086 \
  -v influxdb-data:/var/lib/influxdb2 \
  influxdb:2.7
```

### Initial Setup in InfluxDB UI

1. Navigate to `http://localhost:8086`
2. Create organization: **incubator**
3. Create bucket: **neonatal_icu_db**
4. Generate API token with read/write permissions
5. Update token in `init_db.py` and `api_server.py`

---

## 🔗 Entity-Relationship Model

```
┌─────────────────────────────────────────────────────────────────────────┐
│                       NeoGuard Database Schema                          │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│   ┌──────────────┐           ┌───────────────┐                          │
│   │   patient    │◄──────────┤  sensor_data  │                          │
│   │  (Measurement)│  patient  │  (Measurement)│                          │
│   ├──────────────┤    _id    ├───────────────┤                          │
│   │ • patient_id │───────────│ • sensor_id   │                          │
│   │ • name       │           │ • patient_id  │                          │
│   │ • weight     │           │ • sensor_type │                          │
│   │ • gender     │           │ • reading     │                          │
│   │ • status     │           │ • unit        │                          │
│   │ • thresholds │           │ • sensor_state│                          │
│   │   (apnea)    │           └───────────────┘                          │
│   └──────┬───────┘                                                      │
│          │                                                              │
│          │ patient_id                                                   │
│          ▼                                                              │
│   ┌──────────────┐           ┌───────────────────┐                      │
│   │  incubator   │           │   alert_history   │                      │
│   │ (Measurement)│           │   (Measurement)   │                      │
│   ├──────────────┤           ├───────────────────┤                      │
│   │ • incubator_id│◄─────────│ • alert_id        │                      │
│   │ • patient_id │ patient   │ • patient_id      │                      │
│   │ • status     │   _id     │ • alert_type      │                      │
│   │  (Active/    │           │ • severity        │                      │
│   │   Inactive/  │           │ • message         │                      │
│   │   Fault)     │           └───────────────────┘                      │
│   │ • temperature│                                                      │
│   │ • oxygen_level│                                                     │
│   │ • humidity   │                                                      │
│   └──────────────┘                                                      │
│                                                                         │
│   ┌──────────────┐           ┌───────────────────┐                      │
│   │     user     │           │ threshold_settings│                      │
│   │ (Measurement)│           │   (Measurement)   │                      │
│   ├──────────────┤           ├───────────────────┤                      │
│   │ • user_id    │──────────►│ • threshold_id    │                      │
│   │ • name       │ last_     │ • apnea_threshold │                      │
│   │ • role       │ edited_by │ • oxygen_threshold│                      │
│   │ • username   │           │ • last_edited_by  │                      │
│   │ • password   │           └───────────────────┘                      │
│   │ • assigned   │                                                      │
│   │   _patients  │           ┌───────────────────┐                      │
│   └──────────────┘           │   Sepsis Risk     │                      │
│                              │   (ML Model)      │                      │
│                              │   NOT IN DATABASE │                      │
│                              └───────────────────┘                      │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

> **Important**: Sepsis risk is model-driven (ML-based). Sepsis thresholds are NOT stored in the database and cannot be modified by clinicians.

---

## 📊 Measurements Schema

### 1. `patient` - Patient Demographics & Status

Stores core patient information and current health status.

| Column | Type | Category | Description |
|--------|------|----------|-------------|
| `patient_id` | String | **Tag** | Unique identifier (e.g., `baby_001`) |
| `name` | String | Field | Patient full name |
| `date_of_birth` | ISO8601 | Field | Birth date/time |
| `gender` | String | Field | `Male` / `Female` |
| `weight` | Float | Field | Weight in kilograms |
| `current_status` | String | Field | `Stable` / `Alert` / `Critical` |
| `thresholds` | JSON String | Field | Apnea threshold only (sepsis is model-driven) |
| `alerts` | JSON String | Field | Recent alert history |
| `_time` | Timestamp | System | Record timestamp |

**Sample Data Point:**
```python
Point("patient")
    .tag("patient_id", "baby_001")
    .field("name", "Ali Hassan")
    .field("date_of_birth", "2025-12-01T00:00:00Z")
    .field("gender", "Male")
    .field("weight", 2.8)
    .field("current_status", "Stable")
    .field("thresholds", "{'apnea': 85}")  # Sepsis not included
    .time(time.time_ns())
```

---

### 2. `sensor_data` - Continuous Vital Sign Readings

Stores time-series sensor data from medical devices.

| Column | Type | Category | Description |
|--------|------|----------|-------------|
| `sensor_id` | String | **Tag** | Sensor identifier (e.g., `sensor_hr_01`) |
| `patient_id` | String | **Tag** | Associated patient ID |
| `sensor_type` | String | Field | `Heart Rate` / `SpO2` / `Temperature` |
| `reading` | Float | Field | Measured value |
| `unit` | String | Field | `bpm` / `%` / `°C` |
| `sensor_state` | String | Field | `Active` / `Inactive` / `Error` |
| `_time` | Timestamp | System | Reading timestamp |

**Sample Data Point:**
```python
Point("sensor_data")
    .tag("sensor_id", "sensor_hr_01")
    .tag("patient_id", "baby_001")
    .field("sensor_type", "Heart Rate")
    .field("reading", 142.0)
    .field("unit", "bpm")
    .field("sensor_state", "Active")
    .time(timestamp_ns)
```

---

### 3. `incubator` - Incubator Environment & Status

Stores incubator operational parameters.

| Column | Type | Category | Description |
|--------|------|----------|-------------|
| `incubator_id` | String | **Tag** | Incubator identifier (e.g., `inc_A`) |
| `status` | String | Field | **`Active` / `Inactive` / `Fault`** |
| `temperature` | Float | Field | Internal temperature (°C) |
| `oxygen_level` | Float | Field | O₂ percentage |
| `humidity` | Float | Field | Humidity percentage |
| `patient_id` | String | Field | Currently assigned patient |
| `user_id` | String | Field | Responsible caregiver |
| `_time` | Timestamp | System | Status timestamp |

> **Note**: Status uses `Active / Inactive / Fault` (no mode semantics like Operational/Open/Offline).

**Sample Data Point:**
```python
Point("incubator")
    .tag("incubator_id", "inc_A")
    .field("status", "Active")  # Active / Inactive / Fault
    .field("temperature", 37.0)
    .field("oxygen_level", 21.0)
    .field("humidity", 60.0)
    .field("patient_id", "baby_001")
    .field("user_id", "doc_001")
    .time(time.time_ns())
```

---

### 4. `alert_history` - Clinical Alerts & Events

Stores generated alerts and clinical events.

| Column | Type | Category | Description |
|--------|------|----------|-------------|
| `alert_id` | String | **Tag** | Alert identifier |
| `patient_id` | String | **Tag** | Associated patient |
| `alert_type` | String | Field | `Sepsis Alert` / `Apnea Alert` / `Critical Event` |
| `severity` | String | Field | `Red` / `Yellow` / `Green` |
| `message` | String | Field | Alert description |
| `_time` | Timestamp | System | Alert timestamp |

**Severity Mapping:**
| Database Value | Frontend Status | Clinical Priority |
|----------------|-----------------|-------------------|
| `Red` | EMERGENCY | Immediate intervention |
| `Yellow` | WARNING | Requires attention |
| `Green` | STABLE | Normal parameters |

---

### 5. `user` - Healthcare Staff

Stores doctor and nurse information.

| Column | Type | Category | Description |
|--------|------|----------|-------------|
| `user_id` | String | **Tag** | User identifier (e.g., `doc_001`) |
| `name` | String | Field | Full name |
| `role` | String | Field | `Doctor` / `Nurse` |
| `username` | String | Field | Login username |
| `password` | String | Field | Hashed password |
| `assigned_patients` | JSON String | Field | Array of patient IDs |
| `_time` | Timestamp | System | Record timestamp |

---

### 6. `threshold_settings` - Alert Configuration

Stores customizable alert threshold values.

| Column | Type | Category | Description |
|--------|------|----------|-------------|
| `threshold_id` | String | **Tag** | Settings identifier |
| `apnea_threshold` | Float | Field | Apnea/vibration risk trigger (%) |
| `oxygen_threshold` | Float | Field | Oxygen level trigger (%) |
| `last_edited_by` | String | Field | User who last modified |
| `_time` | Timestamp | System | Modification timestamp |

> **Important**: `sepsis_threshold` has been **removed**. Sepsis risk is model-driven (ML-based) and cannot be modified by clinicians. This matches the project methodology where sepsis detection is based on machine learning analysis, not manually configured thresholds.

---

## 🛠️ Setup Guide

### Prerequisites

- **Docker** (recommended) or InfluxDB 2.x installed locally
- **Python 3.8+** with `influxdb-client` package
- Network access to port 8086

### Step-by-Step Installation

#### 1. Start InfluxDB Container

```bash
docker run -d \
  --name neoguard-influxdb \
  -p 8086:8086 \
  -e DOCKER_INFLUXDB_INIT_MODE=setup \
  -e DOCKER_INFLUXDB_INIT_USERNAME=admin \
  -e DOCKER_INFLUXDB_INIT_PASSWORD=neoguard123 \
  -e DOCKER_INFLUXDB_INIT_ORG=incubator \
  -e DOCKER_INFLUXDB_INIT_BUCKET=neonatal_icu_db \
  -v influxdb-neoguard:/var/lib/influxdb2 \
  influxdb:2.7
```

#### 2. Generate API Token

1. Open **http://localhost:8086** in browser
2. Login with credentials above
3. Navigate to **Data → API Tokens**
4. Click **Generate API Token → All Access Token**
5. Copy the generated token

#### 3. Update Configuration

Edit `init_db.py` and `api_server.py`:

```python
token = "YOUR_GENERATED_TOKEN_HERE"
```

#### 4. Install Python Dependencies

```bash
pip install influxdb-client
```

#### 5. Initialize Database

```bash
python init_db.py
```

Expected output:
```
Connecting to InfluxDB at http://localhost:8086...
Successfully wrote 13 data points to bucket 'neonatal_icu_db'.
Go to your InfluxDB Data Explorer to visualize.
```

---

## 📝 Initialization Script

The `init_db.py` script populates the database with sample data:

### Data Summary

| Measurement | Records | Description |
|-------------|---------|-------------|
| `patient` | 2 | Sample neonatal patients |
| `sensor_data` | 3 | HR, SpO2, Temperature readings |
| `user` | 2 | 1 Doctor, 1 Nurse |
| `alert_history` | 3 | Sample clinical alerts |
| `incubator` | 2 | Incubator configurations |
| `threshold_settings` | 2 | Alert threshold presets (apnea, oxygen only) |

### Script Structure

```python
from influxdb_client import InfluxDBClient, Point, WriteOptions
from influxdb_client.client.write_api import SYNCHRONOUS

# Configuration
url = "http://localhost:8086"
token = "your-token"
org = "incubator"
bucket = "neonatal_icu_db"

# Initialize client
client = InfluxDBClient(url=url, token=token, org=org)
write_api = client.write_api(write_options=SYNCHRONOUS)

# Write data points...
write_api.write(bucket=bucket, org=org, record=all_points)
client.close()
```

---

## 🔍 Flux Query Examples

### Query All Patients

```flux
from(bucket: "neonatal_icu_db")
    |> range(start: -30d)
    |> filter(fn: (r) => r._measurement == "patient")
    |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
    |> group(columns: ["patient_id"])
    |> sort(columns: ["_time"], desc: true)
    |> limit(n: 1)
```

### Query Latest Sensor Readings

```flux
from(bucket: "neonatal_icu_db")
    |> range(start: -1h)
    |> filter(fn: (r) => r._measurement == "sensor_data")
    |> filter(fn: (r) => r.patient_id == "baby_001")
    |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
    |> sort(columns: ["_time"], desc: true)
    |> limit(n: 1)
```

### Query Alert History

```flux
from(bucket: "neonatal_icu_db")
    |> range(start: -7d)
    |> filter(fn: (r) => r._measurement == "alert_history")
    |> filter(fn: (r) => r.severity == "Red")
    |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
    |> sort(columns: ["_time"], desc: true)
    |> limit(n: 50)
```

### Calculate Average Heart Rate

```flux
from(bucket: "neonatal_icu_db")
    |> range(start: -24h)
    |> filter(fn: (r) => r._measurement == "sensor_data")
    |> filter(fn: (r) => r._field == "reading")
    |> filter(fn: (r) => r.sensor_id =~ /sensor_hr_*/)
    |> aggregateWindow(every: 1h, fn: mean)
    |> yield(name: "hourly_avg_hr")
```

---

## 🔌 Data Access Layer

### Python Client Usage

```python
from influxdb_client import InfluxDBClient

def get_influx_client():
    """Create and return an InfluxDB client"""
    return InfluxDBClient(
        url="http://localhost:8086",
        token="your-token",
        org="incubator"
    )

# Query example
client = get_influx_client()
query_api = client.query_api()
result = query_api.query(flux_query, org="incubator")
client.close()
```

### Write Data Example

```python
from influxdb_client import Point
from influxdb_client.client.write_api import SYNCHRONOUS

client = get_influx_client()
write_api = client.write_api(write_options=SYNCHRONOUS)

point = Point("sensor_data") \
    .tag("sensor_id", "sensor_hr_01") \
    .tag("patient_id", "baby_001") \
    .field("reading", 145.0) \
    .field("sensor_type", "Heart Rate")

write_api.write(bucket="neonatal_icu_db", record=point)
client.close()
```

---

## 📁 Database Files

| File | Purpose |
|------|---------|
| `init_db.py` | Database initialization with sample data |
| `api_server.py` | Flask API with InfluxDB queries |
| `requirements.txt` | Python dependencies (`influxdb-client`) |

---

## 🔒 Security Considerations

> [!WARNING]
> **Production Deployment**: The current configuration uses hardcoded tokens for development. For production:
> - Store tokens in environment variables
> - Use InfluxDB's built-in authentication
> - Enable HTTPS for database connections
> - Implement token rotation policies

---

<div align="center">

**Part of the NeoGuard NICU Monitoring System** 🏥

</div>
