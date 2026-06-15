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

**File:** [neoguard_config.py](file:///c:/Users/Youssef Reda/Desktop/GRAD/Cognitive-Incubator/neoguard-nicu-monitor (updated) (last)/backend/neoguard_config.py)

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

**File:** [actuators/driver.py](file:///c:/Users/Youssef Reda/Desktop/GRAD/Cognitive-Incubator/neoguard-nicu-monitor (updated) (last)/backend/actuators/driver.py)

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

**File:** [control/apnea_prevention.py](file:///c:/Users/Youssef Reda/Desktop/GRAD/Cognitive-Incubator/neoguard-nicu-monitor (updated) (last)/backend/control/apnea_prevention.py)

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
