# NeoGuard Server Deployment Log

This document records the exact configuration, file locations, and commands used to deploy the NeoGuard NICU Monitor on the DigitalOcean Ubuntu server. 

## 🌐 URLs & Access

| Resource | URL / Access |
|---|---|
| **Main Dashboard (Frontend)** | `https://neoguard.eightyeightevents.me` |
| **Backend API (Swagger Docs)** | `https://neoguard.eightyeightevents.me/docs` |
| **InfluxDB Dashboard** | `https://influxdb.eightyeightevents.me` |
| **InfluxDB Login** | User: `admin` | Password: *(see password manager — do not commit real credentials here)* |

---

## 📂 Key File Locations on the Server

### 1. Project Files
* **Root Directory:** `/var/www/Cognitive-Incubator/neoguard-nicu-monitor (updated) (last)`
* **Frontend Build (Static Files):** `.../frontend/dist`
* **Python Virtual Environment:** `.../venv`
* **Backend Environment File:** `.../.env` (Contains InfluxDB tokens and CORS settings)

### 2. Nginx Configurations
* **Main App (Frontend + Backend API):** `/etc/nginx/sites-available/neoguard`
* **InfluxDB Proxy:** `/etc/nginx/sites-available/influxdb`

### 3. Systemd Service Files
* **Backend Service:** `/etc/systemd/system/neoguard-backend.service`
* **Backend Startup Script:** `/usr/local/bin/neoguard-start.sh`
* **InfluxDB Service:** `/etc/systemd/system/influxdb.service`

### 4. InfluxDB Data & Binaries
* **InfluxDB Executable:** `/usr/local/bin/influxd`
* **Influx CLI Executable:** `/usr/local/bin/influx`
* **Data & Engine Directory:** `/var/lib/influxdb2`

---

## ⚙️ Service Architectures

### 1. InfluxDB (Database)
Installed directly via the official Linux AMD64 binary tarball (v2.7.6) to avoid package manager issues.
* Runs on port **8086** bound to `127.0.0.1` (localhost only).
* Reverse proxied by Nginx via the `influxdb.eightyeightevents.me` subdomain to provide HTTPS access.
* Configured with Organization `NeoGuard` and Bucket `sensor_data`.

### 2. FastAPI Backend
Runs via a Python 3.12 virtual environment using Uvicorn.
* Runs on port **8001** bound to `127.0.0.1` (localhost only).
* Reverse proxied by Nginx under the `/api/` and `/docs` paths on the main domain.
* Wrapped in a shell script (`neoguard-start.sh`) to activate the virtual environment safely before executing Uvicorn.

### 3. React Frontend
Built statically via Vite (`npm run build`).
* Served directly by Nginx from the `frontend/dist` folder.
* Configured via a `.env` file during the build process to point to `VITE_API_BASE_URL=https://neoguard.eightyeightevents.me/api`.

---

## 🛠️ Useful Commands for Maintenance

### Checking Service Status
```bash
# Check Backend API status
sudo systemctl status neoguard-backend

# Check InfluxDB Database status
sudo systemctl status influxdb

# Check Nginx Web Server status
sudo systemctl status nginx
```

### Viewing Logs (Debugging)
```bash
# View live logs for the FastAPI backend (Press Ctrl+C to exit)
sudo journalctl -u neoguard-backend -f -n 100

# View live logs for InfluxDB
sudo journalctl -u influxdb -f -n 100

# View Nginx error logs (Useful if getting 502 Bad Gateway)
sudo tail -f /var/log/nginx/error.log
```

### Restarting Services (After Updates)
```bash
# Restart Backend (Do this if you change backend Python code or .env)
sudo systemctl restart neoguard-backend

# Restart Nginx (Do this if you change files in /etc/nginx/)
sudo nginx -t && sudo systemctl reload nginx

# Restart InfluxDB 
sudo systemctl restart influxdb
```

### Updating the Application

**To update the Backend:**
```bash
cd "/var/www/Cognitive-Incubator/neoguard-nicu-monitor (updated) (last)"
git pull
source venv/bin/activate
pip install -r requirements.txt
sudo systemctl restart neoguard-backend
```

**To update the Frontend:**
```bash
cd "/var/www/Cognitive-Incubator/neoguard-nicu-monitor (updated) (last)/frontend"
git pull
npm install
npm run build
sudo systemctl reload nginx
```

### Generating Demo Data
If the database is empty and you need ML predictions to work immediately:
```bash
cd "/var/www/Cognitive-Incubator/neoguard-nicu-monitor (updated) (last)"
source venv/bin/activate
python backend/dev_tools/seed_influx_demo_data.py --scenario sepsis
```
