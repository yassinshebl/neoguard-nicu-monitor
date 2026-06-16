# NeoGuard System Logic — Phases 1–3

## Overview

The system has three foundational layers built so far, each depending on the one below it:

```mermaid
graph TD
    A["Phase 1: Central Configuration<br/>(neoguard_config.py)"] --> B["Phase 2: Hardware Abstraction Layer<br/>(actuators/driver.py)"]
    B --> C["Phase 3: Apnea Prevention State Machine<br/>(control/apnea_prevention.py)"]
    C --> D["ML Apnea Predictions<br/>(existing apnea_service.py)"]
```

---

## Phase 1 — Central Configuration

**File:** [neoguard_config.py](file:///d:/UNI/sem%209/Cognitive-Incubator/neoguard-nicu-monitor%20(updated)%20(last)/backend/neoguard_config.py)

### Purpose

Every threshold, timing value, GPIO pin, and operating mode is defined in **one place**. Nothing is hardcoded inside business logic.

### Key Design Decisions

| Decision | Rationale |
|---|---|
| `@dataclass` with `field(default_factory=...)` | Each field reads its env var lazily at construction time |
| `SIMULATION_MODE = True` by default | Prevents accidental hardware activation during development |
| `GPIO_ENABLED = False` by default | Double safety — even if simulation is off, GPIO won't activate |
| `validate()` method | Catches inconsistencies like inverted thresholds before runtime |
| Module-level `cfg` singleton | Import `from backend.neoguard_config import cfg` anywhere |

### Configuration Hierarchy

```text
Environment Variable (highest priority)
    ↓ fallback
Default value in NeoGuardConfig dataclass
```

### Threshold Relationships

The thermal thresholds **must** be ordered correctly to create proper hysteresis:

```text
LOW_TEMP_WARNING (35.5)
    < HEATER_ON_BELOW (36.2)
        < TARGET_AIR_TEMP (36.5)
            < HEATER_OFF_ABOVE (36.7)
                < HIGH_TEMP_WARNING (37.5)
                    < CRITICAL_HIGH_TEMP (38.0)
```

The `validate()` method checks this ordering and returns warnings if broken.

---

## Phase 2 — Hardware Abstraction Layer (HAL)

**File:** [actuators/driver.py](file:///d:/UNI/sem%209/Cognitive-Incubator/neoguard-nicu-monitor%20(updated)%20(last)/backend/actuators/driver.py)

### Purpose

Decouple actuator control from hardware. Business logic calls `driver.set_vibrators(True)` without knowing if it's writing to a GPIO pin or just logging.

### Architecture

```mermaid
classDiagram
    class ActuatorDriver {
        <<abstract>>
        +set_vibrators(enabled: bool)
        +set_heater(enabled: bool)
        +set_fan(enabled: bool)
        +set_buzzer(enabled: bool)
        +all_off()
        +get_state() ActuatorState
        +shutdown()
    }

    class SimulationActuatorDriver {
        -_vibrators: bool
        -_heater: bool
        -_fan: bool
        -_buzzer: bool
        -_change_log: list
        +get_change_log() list
    }

    class RaspberryPiGPIOActuatorDriver {
        -_gpio: RPi.GPIO
        -_config: NeoGuardConfig
        -_set_pin(pin, high)
        -_safe_cleanup()
    }

    ActuatorDriver <|-- SimulationActuatorDriver
    ActuatorDriver <|-- RaspberryPiGPIOActuatorDriver
```

### Factory Selection Logic

```python
def create_actuator_driver(config):
    if config.SIMULATION_MODE:
        return SimulationActuatorDriver()        # ← Default path
    if not config.GPIO_ENABLED:
        return SimulationActuatorDriver()        # ← Safety fallback
    return RaspberryPiGPIOActuatorDriver(config)  # ← Real hardware
```

### Safety Guarantees

| Rule | How It's Enforced |
|---|---|
| All actuators OFF at startup | Constructor sets all states to `False` |
| All actuators OFF at shutdown | `shutdown()` calls `all_off()` then GPIO cleanup |
| Duplicate state changes ignored | `if enabled != self._vibrators:` guard |
| Every change timestamped | `_record_change()` logs with UTC ISO timestamp |
| GPIO errors don't crash the system | `try/except` around every pin operation |

### Simulation Driver Change Log

The `SimulationActuatorDriver` maintains a full history:

```python
driver.set_vibrators(True)
driver.set_heater(True)
driver.set_vibrators(False)

driver.get_change_log()
# [
#   {"timestamp": "2026-06-02T...", "actuator": "vibrators", "state": "ON"},
#   {"timestamp": "2026-06-02T...", "actuator": "heater",    "state": "ON"},
#   {"timestamp": "2026-06-02T...", "actuator": "vibrators", "state": "OFF"},
# ]
```

This is used by automated tests to verify that the correct sequence of ON/OFF transitions occurred.

---

## Phase 3 — Apnea Prevention State Machine

**File:** [control/apnea_prevention.py](file:///d:/UNI/sem%209/Cognitive-Incubator/neoguard-nicu-monitor%20(updated)%20(last)/backend/control/apnea_prevention.py)

### The Core Rule

```text
When the apnea ML model predicts MEDIUM or HIGH risk:
    → Start mattress vibration for 10 minutes
    → Alternate ON (10s) and OFF (20s) within that session
    → Do NOT restart if another elevated prediction arrives
    → After 10 min, enter cooldown (5 min)
    → After cooldown, return to IDLE

If CONFIRMED apnea is detected at any time:
    → STOP vibration immediately
    → Enter EMERGENCY_STOPPED
    → Wait for caregiver acknowledgment
```

> [!IMPORTANT]
> **Predicted apnea risk ≠ Confirmed apnea.** The ML model estimates *future risk*. Confirmed apnea means breathing has *actually stopped*. These are two separate systems.

### State Diagram

```mermaid
stateDiagram-v2
    [*] --> IDLE : System enabled
    [*] --> DISABLED : PREVENTION_ENABLED=False

    IDLE --> PREVENTION_ACTIVE : Medium/High risk prediction
    IDLE --> IDLE : Low risk (no action)

    PREVENTION_ACTIVE --> COOLDOWN : Session timer expires (10 min)
    PREVENTION_ACTIVE --> EMERGENCY_STOPPED : Confirmed apnea detected
    PREVENTION_ACTIVE --> PREVENTION_ACTIVE : Repeated prediction (timer NOT restarted)

    COOLDOWN --> IDLE : Cooldown timer expires (5 min)
    COOLDOWN --> COOLDOWN : Prediction during cooldown (ignored)

    EMERGENCY_STOPPED --> IDLE : Caregiver acknowledges

    DISABLED --> IDLE : enable() called
```

### Risk Classification

The system re-classifies risk based on the **probability value** from the ML model, regardless of the label string:

```text
probability >= 0.70  →  HIGH
probability >= 0.30  →  MEDIUM
probability <  0.30  →  LOW
```

This ensures consistency even if the ML service sends different label conventions.

### Vibration Cycling Pattern

During a `PREVENTION_ACTIVE` session, the vibrators follow this repeating cycle:

```text
Time within session:  0s ──── 10s ──── 30s ──── 40s ──── 60s ────...
Vibrators:           [  ON  ][  OFF         ][  ON  ][  OFF         ]
                     ├─ 10s ─┤├──── 20s ────┤├─ 10s ─┤├──── 20s ────┤
                     └─── one cycle = 30s ──┘
```

The `tick()` method determines the current phase:

```python
position_in_cycle = elapsed_in_session % cycle_duration  # e.g., 30s
should_be_on = position_in_cycle < VIBRATION_ON_SEC       # e.g., < 10
```

This is a **stateless calculation** — it always produces the correct answer regardless of how many ticks were missed.

### Non-Blocking Design

The state machine does **not** use `asyncio.sleep()`, `time.sleep()`, or background threads. Instead:

1. External code calls `manager.tick()` periodically (every sensor cycle, ~3-5 seconds)
2. `tick()` checks the current time against stored deadlines
3. If a deadline has passed, it transitions to the next state

```text
Sensor Loop:
  read sensors → run ML → call manager.on_apnea_prediction() → call manager.tick()
                                                                        ↓
                                                              checks time, toggles vibrators
```

This design has several benefits:
- **Testable**: inject a `FakeClock` to skip 10 minutes instantly
- **No thread safety issues**: all logic runs in the same thread
- **No missed timers**: `tick()` catches up even if called late
- **FastAPI compatible**: doesn't block request handlers

### Event Emission

Every significant action emits an event through the `on_event` callback:

| Event Type | When |
|---|---|
| `APNEA_RISK_LOW` | ML prediction below threshold |
| `APNEA_RISK_MEDIUM` | ML prediction in medium range |
| `APNEA_RISK_HIGH` | ML prediction in high range |
| `PREVENTION_SESSION_STARTED` | New session begins |
| `VIBRATION_ON` | Vibrators switch ON |
| `VIBRATION_OFF` | Vibrators switch OFF |
| `PREVENTION_SESSION_COMPLETED` | 10-minute session finishes normally |
| `PREVENTION_SESSION_CANCELLED` | Confirmed apnea or system disabled |
| `PREVENTION_COOLDOWN_STARTED` | Cooldown period begins |
| `PREVENTION_COOLDOWN_COMPLETED` | Cooldown finishes, back to IDLE |

These events flow to Phase 8 (InfluxDB Event Logger) for permanent storage.

### API Status Output

The `get_status()` method returns a snapshot for the REST API:

```json
{
  "prevention_state": "PREVENTION_ACTIVE",
  "vibration_active": true,
  "session_remaining_sec": 482.0,
  "cooldown_remaining_sec": 0.0,
  "trigger_risk_level": "high",
  "trigger_probability": 0.78
}
```

### How It All Connects

```mermaid
sequenceDiagram
    participant S as Sensor Loop
    participant ML as Apnea ML Model
    participant PM as PreventionManager
    participant D as ActuatorDriver
    participant HW as Hardware/Log

    S->>ML: sensor data
    ML->>PM: on_apnea_prediction("high", 0.78)
    PM->>PM: State: IDLE → PREVENTION_ACTIVE
    PM->>D: set_vibrators(True)
    D->>HW: GPIO pin HIGH / log "vibrators → ON"

    loop Every 3-5 seconds
        S->>PM: tick()
        PM->>PM: Check time, toggle vibrators
        PM->>D: set_vibrators(True/False)
    end

    Note over PM: 10 minutes elapsed
    PM->>PM: State: PREVENTION_ACTIVE → COOLDOWN
    PM->>D: set_vibrators(False)

    Note over PM: 5 minutes elapsed
    PM->>PM: State: COOLDOWN → IDLE
```

---

## Test Strategy

All tests use a `FakeClock` class that allows instant time advancement:

```python
class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start
    def __call__(self):
        return self.now
    def advance(self, seconds):
        self.now += seconds
```

A 10-minute session can be tested in < 0.01 seconds:

```python
mgr.on_apnea_prediction("high", 0.85)   # Start session
clock.advance(601)                        # Skip 10 min + 1s
mgr.tick()                                # Session completes
assert mgr.state == PreventionState.COOLDOWN
```

### Test Coverage Summary

| Test Category | Count | Status |
|---|---|---|
| Central config defaults | 14 | ✅ |
| Config validation | 6 | ✅ |
| Config env overrides | 6 | ✅ |
| Config singleton | 1 | ✅ |
| HAL startup/shutdown | 7 | ✅ |
| HAL state transitions | 5 | ✅ |
| HAL logging | 5 | ✅ |
| HAL factory | 4 | ✅ |
| HAL ActuatorState | 2 | ✅ |
| Prevention: low risk | 2 | ✅ |
| Prevention: medium/high risk | 4 | ✅ |
| Prevention: no timer restart | 2 | ✅ |
| Prevention: vibration cycling | 2 | ✅ |
| Prevention: completion | 2 | ✅ |
| Prevention: cooldown | 4 | ✅ |
| Prevention: API status | 5 | ✅ |
| Prevention: simulation logging | 3 | ✅ |
| **Total** | **74** | **All passed** |

---

## Phase 4 — Sensor Data Pipeline

**File:** [sensor_writer_influx.py](file:///d:/UNI/sem%209/Cognitive-Incubator/neoguard-nicu-monitor%20(updated)%20(last)/sensor_writer_influx.py)

### Purpose

Reads physical I2C sensors (MAX30102 PPG + SHT31 temperature/humidity) on the Raspberry Pi and writes structured measurements to InfluxDB. Optionally forwards live PPG data to the FastAPI backend for real-time apnea detection.

### Architecture

```mermaid
graph LR
    subgraph "Raspberry Pi (Edge Node)"
        MAX["MAX30102<br/>HR / SpO2 / PPG"]
        SHT["SHT31<br/>Temp / Humidity"]
        SR["SensorReader<br/>(background thread)"]
        MAX --> SR
        SHT --> SR
    end

    subgraph "Remote Server"
        IDB["InfluxDB<br/>(sensor_data bucket)"]
        API["FastAPI Backend<br/>(apnea live endpoint)"]
        FE["React Frontend<br/>(reads from InfluxDB)"]
    end

    SR -->|"InfluxWriter<br/>(HTTPS)"| IDB
    SR -.->|"Optional<br/>POST /api/.../live"| API
    IDB -->|"Flux queries"| FE
```

### Three InfluxDB Measurements

The writer produces three distinct measurements per write cycle:

| Measurement | Tags | Fields | Purpose |
|---|---|---|---|
| `physiological_vitals` | `patient_id`, `incubator_id`, `source` | `heart_rate`, `spo2`, `skin_temp`, `ir_raw`, `red_raw` | Patient vitals |
| `incubator_environment` | `incubator_id`, `source` | `air_temp`, `humidity` | Environmental monitoring |
| `system_status` | `incubator_id` | `ppg_status`, `temperature_sensor_status`, `database_status`, `hardware_mode` | Hardware health |

> [!IMPORTANT]
> Fields with `None` values are **skipped entirely** (not written as 0 or empty). This prevents phantom readings from confusing the frontend's data visualization.

### SensorReader Thread Model

The `SensorReader` runs a single background thread that:

1. Samples MAX30102 at ~100 Hz for beat detection (peak-finding algorithm)
2. Reads SHT31 once per second
3. Calculates HR from inter-beat intervals, SpO2 from red/IR ratio
4. Stores results in a thread-safe `_latest` dictionary

```text
Main Thread:                       Background Thread:
┌──────────────┐                   ┌──────────────────────────────┐
│ Sleep(1.0s)  │                   │ Loop @ 10ms:                 │
│ get_latest() ├──── lock ────────>│   MAX30102.getIR() / getRed()│
│ write_influx │                   │   Beat detection (peak-find) │
│ print status │                   │   Every 1s: SHT31 read       │
└──────────────┘                   │   Update _latest (locked)    │
                                   └──────────────────────────────┘
```

### Live Apnea Detection Forwarding

When `--enable-apnea-detection-call` is passed:

1. Each sensor cycle spawns a short-lived daemon thread
2. Thread POSTs HR + SpO2 to `{backend_url}/api/patients/{patient_id}/apnea-detection/live`
3. Backend runs the ML model and optionally stores the result
4. Non-blocking — main loop never waits for the API response

### CLI Configuration

All parameters support both CLI flags and environment variables (via `.env` file):

| Parameter | CLI Flag | Env Var | Default |
|---|---|---|---|
| Patient ID | `--patient-id` | `PATIENT_ID` | `baby_001` |
| Incubator ID | `--incubator-id` | `INCUBATOR_ID` | `incubator_01` |
| I2C Bus | `--i2c-bus` | `I2C_BUS` | `3` |
| Write Interval | `--write-interval` | `WRITE_INTERVAL` | `1.0` |
| InfluxDB URL | `--influx-url` | `INFLUX_URL` | `https://influxdb.galalabot.app` |
| InfluxDB Org | `--influx-org` | `INFLUX_ORG` | `NeoGuard` |
| InfluxDB Bucket | `--influx-bucket` | `INFLUX_BUCKET` | `sensor_data` |
| InfluxDB Token | `--influx-token` | `INFLUX_TOKEN` | *(required)* |
| Backend URL | `--backend-url` | `NEOGUARD_API_URL` | `https://neoguard.galalabot.app` |
| Live Forward | `--enable-apnea-detection-call` | `ENABLE_APNEA_DETECTION_CALL` | `false` |

### Example Run Command (Raspberry Pi)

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

## Phase 5 — Deployment Architecture & Networking

### Purpose

Documents the production deployment topology: how the Raspberry Pi edge node, the remote server, and the user's browser communicate.

### Network Topology

```mermaid
graph TB
    subgraph "Raspberry Pi (Edge)"
        SW["sensor_writer_influx.py"]
    end

    subgraph "Remote Server (galalabot.app)"
        NGINX["Nginx Reverse Proxy<br/>(ports 80/443)"]
        FASTAPI["FastAPI Backend<br/>(127.0.0.1:8001)"]
        INFLUX["InfluxDB<br/>(127.0.0.1:8086)"]
        STATIC["React Frontend<br/>(static files in /dist)"]
    end

    subgraph "User Browser"
        BROWSER["Browser"]
    end

    SW -->|"HTTPS"| NGINX
    NGINX -->|"/api/* → proxy_pass"| FASTAPI
    NGINX -->|"influxdb.galalabot.app → proxy_pass"| INFLUX
    NGINX -->|"neoguard.galalabot.app → static files"| STATIC
    BROWSER -->|"HTTPS"| NGINX
```

### Nginx Virtual Hosts

Two server blocks route traffic:

| Domain | Purpose | Upstream |
|---|---|---|
| `neoguard.galalabot.app` | Frontend (static) + Backend API | Static `/dist` + proxy to `127.0.0.1:8001` |
| `influxdb.galalabot.app` | InfluxDB HTTP API | Proxy to `127.0.0.1:8086` |

#### Frontend + API (neoguard.galalabot.app)

```nginx
server {
    server_name neoguard.galalabot.app;

    root "/var/www/Cognitive-Incubator/neoguard-nicu-monitor (updated) (last)/frontend/dist";
    index index.html;

    # API reverse proxy
    location /api/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # SPA fallback — serves index.html for all non-file routes
    location / {
        try_files $uri $uri/ /index.html;
    }

    listen 443 ssl;  # Certbot managed
}
```

#### InfluxDB Proxy (influxdb.galalabot.app)

```nginx
server {
    server_name influxdb.galalabot.app;

    location / {
        proxy_pass http://127.0.0.1:8086;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-Host $host;

        # WebSocket support for InfluxDB subscriptions
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";

        proxy_read_timeout 90;
    }

    listen 443 ssl;  # Certbot managed
}
```

### CORS Configuration

The backend's `CORS_ORIGINS` environment variable controls which origins can call the API:

```text
CORS_ORIGINS=https://neoguard.galalabot.app,http://localhost:5173,http://localhost:3000
```

- `https://neoguard.galalabot.app` — production frontend
- `http://localhost:5173` — local Vite dev server
- `http://localhost:3000` — alternative local dev

### Server Port Map

| Port | Service | Binding | Purpose |
|---|---|---|---|
| 443 | Nginx | `0.0.0.0` (public) | HTTPS termination, static files, reverse proxy |
| 8001 | FastAPI (`uvicorn`) | `127.0.0.1` (internal) | Backend REST API |
| 8086 | InfluxDB (`influxd`) | `127.0.0.1` (internal) | Time-series database |

> [!NOTE]
> Ports 8001 and 8086 are **only accessible via Nginx**. They bind to `127.0.0.1` and are not exposed to the public internet.

### Environment Variable Reference

The root `.env` file configures both the backend and the sensor writer:

| Variable | Value | Used By |
|---|---|---|
| `INFLUX_URL` | `https://influxdb.galalabot.app` | Backend, Sensor Writer |
| `INFLUX_TOKEN` | *(redacted)* | Backend, Sensor Writer |
| `INFLUX_ORG` | `NeoGuard` | Backend, Sensor Writer |
| `INFLUX_BUCKET` | `sensor_data` | Backend, Sensor Writer |
| `PATIENT_ID` | `baby_001` | Backend, Sensor Writer |
| `NEOGUARD_API_URL` | `https://neoguard.galalabot.app` | Sensor Writer (live forward) |
| `SIMULATION_MODE` | `false` *(Pi)* / `true` *(server)* | Backend (actuator driver selection) |
| `GPIO_ENABLED` | `true` *(Pi)* / `false` *(server)* | Backend (GPIO pin access) |
| `DEPLOYMENT_ROLE` | `raspberry_pi` / `server` | Backend (startup behavior) |
| `ENABLE_CONTROL_LOOP` | `true` *(Pi)* / `false` *(server)* | Backend (control loop startup) |
| `CORS_ORIGINS` | `https://neoguard.galalabot.app,...` | Backend (allowed origins) |

> [!NOTE]
> The patient ID is now standardized to `baby_001` across all components. Both the sensor writer and the backend default to `baby_001`.

---

## Known Issues & Fixes

### EventLog.tsx — Null Property Crash

**File:** [EventLog.tsx](file:///d:/UNI/sem%209/Cognitive-Incubator/neoguard-nicu-monitor%20(updated)%20(last)/frontend/components/EventLog.tsx)

**Problem:** The frontend crashed when navigating to a patient's detailed data view. The `EventLog` component called methods like `.toLowerCase()` on event properties (`severity`, `event_type`, `message`) that could be `null` or `undefined` when querying incomplete or mock database entries.

**Fix:** Added null-safe guards throughout the component:

```diff
- const sev = severity.toLowerCase();
+ const sev = severity ? severity.toLowerCase() : '';

- event.event_type.toLowerCase().includes(search.toLowerCase())
+ (event.event_type || '').toLowerCase().includes(search.toLowerCase())
```

**Root Cause:** InfluxDB event records written by earlier development/testing phases had incomplete fields. The React component assumed all fields would always be present.

---

## Phase 6 — Deployment Role Separation

### Purpose

The real system has two deployment targets:

- **Server** (`galalabot.app`): Hosts the FastAPI backend, React frontend, and InfluxDB. Serves the dashboard and API endpoints. **Never controls hardware.**
- **Raspberry Pi**: Connected to physical sensors, GPIO relays, and Arduino vibration motors. Runs the sensor writer and (optionally) a local backend with the hardware control loop.

### Design

Two new environment variables control deployment behavior:

| Variable | Values | Default | Purpose |
|---|---|---|---|
| `DEPLOYMENT_ROLE` | `server`, `raspberry_pi` | `server` | Which machine this backend runs on |
| `ENABLE_CONTROL_LOOP` | `true`, `false` | `false` | Whether to start the hardware control loop |

### Startup Logic

```mermaid
flowchart TD
    START["FastAPI Startup (lifespan)"] --> CHECK{"ENABLE_CONTROL_LOOP=true<br/>AND<br/>DEPLOYMENT_ROLE=raspberry_pi?"}
    CHECK -->|Yes| HW["initialize_hardware()<br/>Create real GPIO driver + Arduino client<br/>Rebuild prevention_manager, thermal, humidity"]
    HW --> LOOP["Start run_system_control_loop()"]
    CHECK -->|No| SKIP["Skip hardware init<br/>Use SimulationActuatorDriver defaults<br/>Log: API-only mode"]
    LOOP --> RUN["Backend running with hardware control"]
    SKIP --> RUN2["Backend running API-only"]
```

### Key Implementation Details

**File:** [system_state.py](file:///d:/UNI/sem%209/Cognitive-Incubator/neoguard-nicu-monitor%20(updated)%20(last)/backend/control/system_state.py)

- Module-level singletons (`driver`, `arduino_client`, `prevention_manager`, etc.) are created with **safe simulation defaults** on import.
- `initialize_hardware()` is called **only** when the Pi mode conditions are met. It replaces the simulation singletons with real hardware drivers.
- Routes that import `system_state` always get valid objects — either simulation (server) or real hardware (Pi).

**File:** [main.py](file:///d:/UNI/sem%209/Cognitive-Incubator/neoguard-nicu-monitor%20(updated)%20(last)/backend/main.py)

- The lifespan handler checks `config.DEPLOYMENT_ROLE` and `config.ENABLE_CONTROL_LOOP`.
- Hardware imports (`run_system_control_loop`, `initialize_hardware`) are deferred inside the conditional block — they never execute on the server.
- Shutdown only calls `driver.shutdown()` / `arduino_client.shutdown()` if hardware was initialized.

### Prevention Routes on Server

**File:** [prevention.py](file:///d:/UNI/sem%209/Cognitive-Incubator/neoguard-nicu-monitor%20(updated)%20(last)/backend/routes/prevention.py)

- Prevention enable/disable/acknowledge routes still work on the server.
- They update the in-memory `prevention_manager` (which uses `SimulationActuatorDriver`).
- Responses include a `deployment` field:

```json
{
  "success": true,
  "status": { "..." },
  "deployment": {
    "deployment_role": "server",
    "hardware_controlled": false,
    "note": "This backend is running in server mode. NO physical actuators were triggered."
  }
}
```

### Current Limitation

> [!IMPORTANT]
> Frontend prevention buttons connected to the server backend do **not** directly trigger actuators on the Raspberry Pi. The server and Pi run independent backend instances.

Future implementation may add a **server-to-Pi command bridge** using:
- MQTT (lightweight pub/sub)
- WebSocket (real-time bidirectional)
- REST polling (Pi polls server for pending commands)
- InfluxDB command bucket (write commands to a shared bucket)

The command bridge is **not implemented yet**.

### Environment Files

| File | Machine | Key Settings |
|---|---|---|
| `.env.pi.example` | Raspberry Pi | `DEPLOYMENT_ROLE=raspberry_pi`, `ENABLE_CONTROL_LOOP=true`, `SIMULATION_MODE=false` |
| `.env.server.example` | Server | `DEPLOYMENT_ROLE=server`, `ENABLE_CONTROL_LOOP=false`, `SIMULATION_MODE=true` |
| `frontend/.env.production.example` | Server | `VITE_API_BASE_URL=https://neoguard.galalabot.app/api` |
| `frontend/.env.development.example` | Dev machine | `VITE_API_BASE_URL=http://localhost:8000/api` |
