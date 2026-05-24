# 🏥 NeoGuard NICU Monitor

**A Real-Time Neonatal Intensive Care Unit Monitoring System**

[![React](https://img.shields.io/badge/React-19.2.3-61DAFB?style=flat-square&logo=react)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.8-3178C6?style=flat-square&logo=typescript)](https://www.typescriptlang.org/)
[![Vite](https://img.shields.io/badge/Vite-6.2-646CFF?style=flat-square&logo=vite)](https://vitejs.dev/)
[![Flask](https://img.shields.io/badge/Flask-Backend-000000?style=flat-square&logo=flask)](https://flask.palletsprojects.com/)
[![InfluxDB](https://img.shields.io/badge/InfluxDB-Time_Series-22ADF6?style=flat-square&logo=influxdb)](https://www.influxdata.com/)

</div>

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Key Features](#-key-features)
- [System Architecture](#-system-architecture)
- [Technology Stack](#-technology-stack)
- [Project Structure](#-project-structure)
- [Data Models](#-data-models)
- [Frontend Components](#-frontend-components)
- [Backend API](#-backend-api)
- [Database Schema](#-database-schema)
- [Installation & Setup](#-installation--setup)
- [Running the Application](#-running-the-application)
- [Role-Based Access](#-role-based-access)
- [Alert System](#-alert-system)

---

## 🔬 Overview

**NeoGuard** is a comprehensive, real-time monitoring system designed specifically for **Neonatal Intensive Care Units (NICU)**. The system provides healthcare professionals with critical vital sign tracking, predictive risk assessment, and instant alert notifications for premature and critically ill newborns.

The application enables continuous monitoring of multiple neonates simultaneously, tracking essential parameters such as:
- **Heart Rate (HR)** - Cardiac activity monitoring
- **Blood Oxygen Saturation (SpO₂)** - Oxygen level tracking
- **Body Temperature** - Thermal regulation monitoring
- **Respiratory Rate** - Breathing pattern analysis
- **Vibration Activity** - Movement/apnea detection via accelerometer
- **Incubator Environment** - Temperature, humidity, oxygen levels

---

## ✨ Key Features

### 🖥️ Real-Time Dashboard
- Grid-based overview of all active neonatal patients
- Live vital sign updates every 3 seconds
- Searchable patient list by ID or name
- Color-coded status indicators (Stable/Warning/Emergency)

### 📊 Patient Detail View
- Comprehensive vital sign display with historical trends
- Interactive line charts using **Recharts** for Heart Rate and SpO₂
- Incubator environment readings (temperature, humidity, oxygen)
- Component diagnostics showing sensor status (ECG, Respirator, Temperature)

### ⚠️ Intelligent Alert System
- Three-tier severity classification:
  - 🟢 **STABLE** - Normal parameters
  - 🟡 **WARNING** - Concerning readings requiring attention
  - 🔴 **EMERGENCY** - Critical conditions requiring immediate intervention
- Alert types: `VIBRATION`, `VITALS`, `HARDWARE`, `ENVIRONMENT`
- Floating alert bar for critical notifications

### 🩺 Role-Based Access Control
- **Doctor Role**: Full access to modify thresholds and system parameters
- **Nurse Role**: Read-only access for monitoring and observation

### 📈 Predictive Risk Detection
- **Vibration Activity Monitoring** - Movement-based apnea detection
- **Sepsis Risk** - Model-driven (ML-based), not clinician-editable
- Customizable apnea threshold settings per patient

---

## 🏗️ System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         CLIENT LAYER                                │
│  ┌───────────────────────────────────────────────────────────────┐  │
│  │                    React 19 Frontend (Vite)                   │  │
│  │  ┌──────────┐ ┌──────────────┐ ┌───────────┐ ┌─────────────┐ │  │
│  │  │  Login   │ │  Dashboard   │ │  Patient  │ │  VitalCard  │ │  │
│  │  │Component │ │  Component   │ │  Detail   │ │  Component  │ │  │
│  │  └──────────┘ └──────────────┘ └───────────┘ └─────────────┘ │  │
│  └───────────────────────────────────────────────────────────────┘  │
│                              │                                       │
│                    API Service (api.ts)                             │
└─────────────────────────────┬───────────────────────────────────────┘
                              │ HTTP REST
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                         SERVER LAYER                                │
│  ┌───────────────────────────────────────────────────────────────┐  │
│  │                  Flask API Server (Python)                    │  │
│  │  ┌──────────┐ ┌──────────────┐ ┌──────────────────────────┐  │  │
│  │  │/patients │ │   /alerts    │ │       /health            │  │  │
│  │  │ Endpoint │ │   Endpoint   │ │       Endpoint           │  │  │
│  │  └──────────┘ └──────────────┘ └──────────────────────────┘  │  │
│  └───────────────────────────────────────────────────────────────┘  │
│                              │                                       │
│                    InfluxDB Client                                  │
└─────────────────────────────┬───────────────────────────────────────┘
                              │ Flux Query
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        DATABASE LAYER                               │
│  ┌───────────────────────────────────────────────────────────────┐  │
│  │                    InfluxDB (Time-Series)                     │  │
│  │  ┌──────────┐ ┌────────────┐ ┌─────────┐ ┌─────────────────┐ │  │
│  │  │ patient  │ │sensor_data │ │incubator│ │  alert_history  │ │  │
│  │  └──────────┘ └────────────┘ └─────────┘ └─────────────────┘ │  │
│  └───────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 🛠️ Technology Stack

### Frontend
| Technology | Version | Purpose |
|------------|---------|---------|
| **React** | 19.2.3 | UI Component Library |
| **TypeScript** | 5.8.2 | Type-Safe JavaScript |
| **Vite** | 6.2.0 | Build Tool & Dev Server |
| **Recharts** | 3.7.0 | Data Visualization Charts |
| **Lucide React** | 0.563.0 | Modern Icon Library |

### Backend
| Technology | Purpose |
|------------|---------|
| **Flask** | Python Web Framework |
| **Flask-CORS** | Cross-Origin Resource Sharing |
| **InfluxDB Client** | Time-Series Database Connection |

### Database
| Technology | Purpose |
|------------|---------|
| **InfluxDB 2.x** | Time-Series Data Storage |
| **Flux Query Language** | Data Querying |

---

## 📁 Project Structure

```
neoguard-nicu-monitor/
├── 📄 index.html              # HTML entry point
├── 📄 index.tsx               # React application entry
├── 📄 App.tsx                 # Main application component
├── 📄 types.ts                # TypeScript type definitions
├── 📄 constants.ts            # Initial data & mock patients
│
├── 📂 components/             # React UI Components
│   ├── 📄 Dashboard.tsx       # NICU overview grid
│   ├── 📄 PatientDetail.tsx   # Individual patient view
│   ├── 📄 Login.tsx           # Authentication screen
│   └── 📄 VitalCard.tsx       # Vital sign display card
│
├── 📂 services/               # API Communication Layer
│   └── 📄 api.ts              # REST API client functions
│
├── 📄 api_server.py           # Flask backend server
├── 📄 init_db.py              # Database initialization script
├── 📄 requirements.txt        # Python dependencies
│
├── 📄 package.json            # Node.js dependencies
├── 📄 tsconfig.json           # TypeScript configuration
├── 📄 vite.config.ts          # Vite build configuration
└── 📄 .env.local              # Environment variables
```

---

## 📦 Data Models

### Baby (Patient) Interface
```typescript
interface Baby {
  id: string;                    // Unique patient ID (e.g., "B-2041")
  name: string;                  // Patient name
  vibrationActivity: number;     // Movement activity level (apnea detection)
  heartRate: number;             // Heart rate in BPM
  spO2: number;                  // Blood oxygen saturation (%)
  temperature: number;           // Body temperature (°C)
  respRate: number;              // Respiratory rate
  status: AlertStatus;           // STABLE | WARNING | EMERGENCY
  thresholds: {
    vibrationLimit: number;      // Vibration/apnea alert threshold
  };
  incubatorReadings: {           // Environment readings
    temp: number;                // Incubator temperature (°C)
    humidity: number;            // Humidity (%)
    oxygen: number;              // Oxygen level (%)
  };
  sensors: {
    respiratory: boolean;        // Respirator sensor status
    heartRate: boolean;          // ECG sensor status
    temperature: boolean;        // Temperature sensor status
  };
  history: VitalHistory[];       // Historical vital readings
}
```

### Alert Event Interface
```typescript
interface AlertEvent {
  id: string;                    // Alert ID
  patientId: string;             // Associated patient
  type: 'VIBRATION' | 'VITALS' | 'HARDWARE' | 'ENVIRONMENT';
  message: string;               // Alert description
  timestamp: string;             // Time of alert
  severity: AlertStatus;         // Alert severity level
}
```

### Enumerations
```typescript
enum AlertStatus {
  STABLE = 'STABLE',
  WARNING = 'WARNING',
  EMERGENCY = 'EMERGENCY'
}

enum UserRole {
  DOCTOR = 'DOCTOR',
  NURSE = 'NURSE'
}
```

---

## 🧩 Frontend Components

### 1. **Login Component** (`Login.tsx`)
- Secure authentication portal
- Role selection (Doctor/Nurse)
- HIPAA compliance notice
- Modern card-based UI with branding

### 2. **Dashboard Component** (`Dashboard.tsx`)
- Displays all patients in a responsive grid layout
- Real-time status badges (Emergency/Warning/Stable)
- Patient search functionality
- Alert history table with severity classification

### 3. **PatientDetail Component** (`PatientDetail.tsx`)
- Comprehensive individual patient view
- **Vital Signs Panel**: HR, SpO₂, Temperature, Vibration Activity
- **Incubator Environment**: Temperature, Humidity, Oxygen readings
- **Trend Chart**: Historical data visualization using Recharts
- **Component Diagnostics**: Sensor status indicators
- **Safety Limits** (Doctor only): Vibration/apnea threshold adjustment

### 4. **VitalCard Component** (`VitalCard.tsx`)
- Reusable vital sign display card
- Supports trend indicators (ascending/descending/stable)
- Color-coded value display

---

## 🔌 Backend API

### Flask Server (`api_server.py`)

The backend provides RESTful API endpoints connecting the React frontend to the InfluxDB database.

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/patients` | GET | Fetch all patients with current vital data |
| `/api/alerts` | GET | Retrieve alert history (last 50 alerts) |
| `/api/health` | GET | Health check for API and database connectivity |

### Data Transformation
The backend transforms InfluxDB records into frontend-compatible formats:
- **Patient Records** → Baby interface
- **Alert Records** → AlertEvent interface
- Severity mapping: Red → EMERGENCY, Yellow → WARNING, Green → STABLE

---

## 🗃️ Database Schema

### InfluxDB Measurements

#### 1. `patient`
| Field | Type | Description |
|-------|------|-------------|
| patient_id | Tag | Unique identifier |
| name | Field | Patient name |
| date_of_birth | Field | Birth date |
| gender | Field | Gender |
| weight | Field | Weight in kg |
| current_status | Field | Current health status |
| thresholds | Field | JSON threshold settings (apnea only) |

#### 2. `sensor_data`
| Field | Type | Description |
|-------|------|-------------|
| sensor_id | Tag | Sensor identifier |
| patient_id | Tag | Associated patient |
| sensor_type | Field | Heart Rate / SpO2 / Temperature |
| reading | Field | Sensor value |
| unit | Field | Measurement unit |
| sensor_state | Field | Active / Inactive |

#### 3. `incubator`
| Field | Type | Description |
|-------|------|-------------|
| incubator_id | Tag | Incubator identifier |
| patient_id | Field | Assigned patient |
| status | Field | **Active / Inactive / Fault** |
| temperature | Field | Internal temperature |
| oxygen_level | Field | O₂ percentage |
| humidity | Field | Humidity level |

#### 4. `alert_history`
| Field | Type | Description |
|-------|------|-------------|
| alert_id | Tag | Alert identifier |
| patient_id | Tag | Associated patient |
| alert_type | Field | Type of alert |
| severity | Field | Red / Yellow / Green |
| message | Field | Alert description |

#### 5. `threshold_settings`
| Field | Type | Description |
|-------|------|-------------|
| threshold_id | Tag | Settings identifier |
| apnea_threshold | Field | Apnea risk trigger (%) |
| oxygen_threshold | Field | Oxygen level trigger (%) |
| last_edited_by | Field | User who last modified |

> **Note**: Sepsis thresholds are not stored in the database. Sepsis risk is **model-driven** (ML-based), not clinician-editable.

---

## 🚀 Installation & Setup

### Prerequisites
- **Node.js** (v18 or higher)
- **Python** (3.8 or higher)
- **InfluxDB 2.x** (running locally or via Docker)

### 1. Clone the Repository
```bash
git clone https://github.com/your-username/neoguard-nicu-monitor.git
cd neoguard-nicu-monitor
```

### 2. Install Frontend Dependencies
```bash
npm install
```

### 3. Install Backend Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure InfluxDB
1. Start InfluxDB (Docker recommended):
   ```bash
   docker run -d -p 8086:8086 influxdb:2.7
   ```
2. Create an organization: `incubator`
3. Create a bucket: `neonatal_icu_db`
4. Generate an API token and update `init_db.py` and `api_server.py`

### 5. Initialize Database
```bash
python init_db.py
```

### 6. Set Environment Variables
Create or edit `.env.local`:
```
GEMINI_API_KEY=your_api_key_here
```

---

## ▶️ Running the Application

### Start the Backend Server
```bash
python api_server.py
```
The API server will run at: `http://localhost:5000`

### Start the Frontend Development Server
```bash
npm run dev
```
The application will be available at: `http://localhost:5173`

### Fallback Mode
If the database is unavailable, the application automatically falls back to **simulated data mode** with pre-configured mock patients, ensuring the UI remains functional for demonstration purposes. The sidebar will show "Simulated Data Mode" indicator.

---

## 👥 Role-Based Access

| Feature | Doctor | Nurse |
|---------|--------|-------|
| View Dashboard | ✅ | ✅ |
| View Patient Details | ✅ | ✅ |
| View Vital History | ✅ | ✅ |
| Change Alert Thresholds | ✅ | ❌ |

---

## 🚨 Alert System

### Emergency Conditions (Immediate Intervention)
- SpO₂ < 90%
- Heart Rate < 100 or > 180 BPM
- Temperature < 35.5°C or > 38.5°C
- Vibration Activity > Threshold (apnea detection)
- Respiratory Rate < 20 or > 70
- Sensor Failure (Heart Rate or Respiratory)

### Warning Conditions (Requires Attention)
- SpO₂ < 94%
- Temperature < 36.0°C or > 38.0°C
- Temperature Sensor Failure

---

## 📝 License

This project is developed as a graduation project for educational purposes.

---

<div align="center">

**Built with ❤️ for Neonatal Care**

</div>
