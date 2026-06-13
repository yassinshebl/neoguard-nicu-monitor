"""
NeoGuard Developer Simulation Control API Routes
================================================
"""

from typing import Optional
from fastapi import APIRouter
from pydantic import BaseModel
from backend.control.system_state import sim_state

router = APIRouter()


class SepsisOverrideRequest(BaseModel):
    percentage: Optional[float] = None


class TempOverrideRequest(BaseModel):
    temp: Optional[float] = None


class HumidityOverrideRequest(BaseModel):
    humidity: Optional[float] = None


@router.post("/api/simulation/trigger-apnea")
def trigger_simulated_apnea():
    """Triggers simulated apnea event (sets simulated_apnea to True)."""
    sim_state.simulated_apnea = True
    sim_state.simulated_apnea_pause = 0.0
    return {"success": True, "message": "Simulated apnea event started"}


@router.post("/api/simulation/trigger-sepsis")
def trigger_simulated_sepsis(req: SepsisOverrideRequest):
    """Sets a simulated sepsis risk percentage override (0.0 to 100.0)."""
    sim_state.simulated_sepsis_pct = req.percentage
    return {
        "success": True,
        "message": f"Simulated sepsis percentage set to {req.percentage}%",
    }


@router.post("/api/simulation/trigger-temp")
def trigger_simulated_temp(req: TempOverrideRequest):
    """Sets a simulated air temperature override (°C)."""
    sim_state.simulated_temp = req.temp
    return {
        "success": True,
        "message": f"Simulated incubator temp set to {req.temp} °C",
    }


@router.post("/api/simulation/trigger-humidity")
def trigger_simulated_humidity(req: HumidityOverrideRequest):
    """Sets a simulated relative humidity override (%)."""
    sim_state.simulated_humidity = req.humidity
    return {
        "success": True,
        "message": f"Simulated incubator humidity set to {req.humidity}%",
    }


@router.post("/api/simulation/reset")
def reset_simulation():
    """Clears all developer simulation overrides, returning to real telemetry."""
    sim_state.reset()
    return {"success": True, "message": "Simulation overrides cleared successfully"}
