import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_health_simple():
    """Verify that the simple backend health endpoint returns healthy."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "NeoGuard FastAPI Backend"}

def test_health_database():
    """Verify that the database health check parses InfluxDB response status."""
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "influxdb" in data
    assert "org" in data
    assert "bucket" in data
