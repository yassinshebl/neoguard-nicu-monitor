"""
NeoGuard System Events Query API Routes
=======================================
"""

from fastapi import APIRouter, Query
from backend import config
from backend.db.event_logger import query_system_events

router = APIRouter()


@router.get("/api/events")
def get_system_events(
    limit: int = Query(50, ge=1, le=200),
    start_range: str = Query("-24h"),
):
    """
    Returns a list of recent system events (alarms, hardware toggles, state machine changes)
    from InfluxDB for display in the dashboard logs panel.
    """
    patient_id = config.PATIENT_ID
    events = query_system_events(
        patient_id=patient_id,
        limit=limit,
        start_range=start_range,
    )
    return events
