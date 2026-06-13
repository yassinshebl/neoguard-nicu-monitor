# NeoGuard Neonatal ICU (NICU) Telemetry Monitor & Actuator Control

Welcome to **NeoGuard**, an integrated physical neonatal ICU patient telemetry monitor, machine learning warning system, and automated actuator control system designed to detect early clinical deterioration risks (Apnea and Sepsis deterioration scoring) from continuous real-time sensor streams and respond dynamically using physical feedback loops.

---

## Key System Features

- **Rule-Based Apnea Prevention State Machine**: Evaluates real-time apnea probabilities from scikit-learn models. Automatically triggers a mattress vibration motor (`GPIO BCM 17`) to stimulate the infant's breathing, tracking cycles of vibration/rest and managing safe cooldown timers.
- **Confirmed Apnea Emergency Stop**: Processes real-time respiration signals, handles motion artifacts when mattress vibration is active, and halts stimulation when patient vitals reach critical thresholds (`SpO₂ < 80%`, `HR < 60 bpm`, or 30s absence), sounding a safety buzzer (`GPIO BCM 23`) and requesting manual caregiver acknowledgment.
- **Hysteresis Thermal Controller**: Actively monitors air temperature and adjusts a heating element (`GPIO BCM 27`) and air fan (`GPIO BCM 22`) using hysteresis threshold logic to maintain stable internal warmth. Features fan post-run cooldowns to purge excess residual heat.
- **InfluxDB System Event Logging**: Automatically records actuator state transitions, safety overrides, and clinical alarms to a dedicated `system_events` time-series measurement.
- **Interactive Simulation Controls**: Features developer overlays in the frontend to trigger apnea, sepsis, thermal, and humidity overrides to verify edge scenarios.
- **Absolute Oxygen Exclusion**: All FiO₂ and incubator oxygen concentration logic is completely excluded from active databases, query clients, APIs, and dashboards, preserving physiological blood oximetry (`SpO₂`) as a vital sign.

---

## Project Structure

The project has been organized into clean, dedicated directories:

* **[backend/]**: Contains the modern Python **FastAPI** service which runs the background actuator control loop, connects to InfluxDB, runs ML inference from binary pickled models, and exposes REST APIs. Includes a robust `pytest` unit test suite under `/tests/`.
* **[frontend/]**: Houses the modern **React Web Client** (Vite + TypeScript) which connects to the FastAPI backend, displays live telemetry, hosts real-time ML diagnostic assessment cards, and features control overrides.
* **[docs/]**: Detailed technical deployment, configuration, and setup guides.
* **Pi Edge Telemetry & Actuator Drivers**:
  - `sensor_writer_influx.py` / `read_sensors_backend_format.py`: Core hardware modules deployed on the Raspberry Pi node to write physical SHT31 ambient and MAX30102 pulse oximeter readings directly to InfluxDB.
  - `backend/actuators/driver.py`: Hardware abstraction layer (HAL) mapping simulated controls to physical Pi GPIO actuators.
* **Continuous Stream Simulator**:
  - `data_writer.py` / `sim.py`: A continuous background vital signs stream generator for local software-only testing.

---

## Quick Start & Deployment Guides

For step-by-step setup, configuration, and execution instructions, please read our dedicated guides inside the `docs/` folder:

1. 💻 **[Local PC Development Setup Guide](/docs/run_local.md)**: Outlines setting up a local InfluxDB instance, seeding telemetry, launching the FastAPI backend server, and running the Vite React dashboard.
2. 🍓 **[Raspberry Pi Edge Hardware Deployment Guide](/docs/run_raspberry_pi.md)**: Walks you through physical SHT31/MAX30102 wiring, connecting GPIO actuator pins, enabling hardware interfaces on the Pi, and running sensor streams.
