import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi import APIRouter
from influxdb_client import InfluxDBClient
from backend import config

router = APIRouter()

@router.get("/health")
def health_simple():
    """Simple backend health status checks."""
    return {"status": "healthy", "service": "NeoGuard FastAPI Backend"}

@router.get("/api/health")
def health_database():
    """Check connectivity to InfluxDB."""
    try:
        client = InfluxDBClient(
            url=config.INFLUX_URL,
            token=config.INFLUX_TOKEN,
            org=config.INFLUX_ORG,
            timeout=5000  # 5s timeout for fast failure
        )
        health_status = client.health()
        client.close()
        
        # InfluxDB health status can be "pass" or "fail"
        is_healthy = health_status.status == "pass"
        
        return {
            "status": "healthy" if is_healthy else "unhealthy",
            "influxdb": health_status.status,
            "org": config.INFLUX_ORG,
            "bucket": config.INFLUX_BUCKET
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e)
        }
