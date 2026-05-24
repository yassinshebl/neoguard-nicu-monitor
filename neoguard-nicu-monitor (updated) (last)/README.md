# NeoGuard Neonatal ICU (NICU) Telemetry Monitor

Welcome to **NeoGuard**, an integrated physical neonatal ICU patient telemetry monitor and machine learning warning system designed to detect early clinical deterioration risks (Apnea and Sepsis deterioration scoring) from continuous real-time sensor streams.

---

## Project Structure

The project has been reorganized into clean, dedicated directories:

* **[backend/]**: Contains the modern Python **FastAPI** service which connects to InfluxDB, processes high-frequency physiological vitals sliding windows (7.5-minute for Apnea, 6-hour for Sepsis), runs ML inference from binary pickled models, and exposes backend REST APIs. Includes a robust `pytest` unit test suite under `/tests/`.
* **[frontend/]**: Houses the modern **React Web Client** (Vite + TypeScript) which connects to the FastAPI backend, displays live vital telemetry charts, and hosts real-time ML diagnostic assessment cards.
* **[docs/]**: Detailed technical deployment, configuration, and setup guides.
* **Pi Edge Telemetry Writers**:
  - `sensor_writer_influx.py` / `read_sensors_backend_format.py`: Core hardware modules deployed on the Raspberry Pi node to write physical SHT31 ambient and MAX30102 pulse oximeter readings directly to InfluxDB.
* **Continuous Stream Simulator**:
  - `data_writer.py` / `sim.py`: A continuous background vital signs stream generator for local software-only testing.

---

## Quick Start & Deployment Guides

For step-by-step setup, configuration, and execution instructions, please read our dedicated guides inside the `docs/` folder:

1. 💻 **[Local PC Development Setup Guide](/docs/run_local.md)**: Outlines setting up a local InfluxDB instance, seeding historical trend telemetry, launching the FastAPI backend server, and launching the Vite React web dashboard.
2. 🍓 **[Raspberry Pi Edge Hardware Deployment Guide](/docs/run_raspberry_pi.md)**: Walks you through physical SHT31/MAX30102 GPIO pin wiring, enabling hardware I2C interfaces on the Pi, package setups, environmental variables, and running sensor streams as automatic `systemd` system boot services.
