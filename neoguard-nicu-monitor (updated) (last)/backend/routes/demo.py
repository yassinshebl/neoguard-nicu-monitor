"""
NeoGuard Committee Demo Mode API Routes
=======================================

These endpoints let the dashboard seed a complete raw demo telemetry timeline
into InfluxDB and activate a demo context. The Raspberry Pi system loop then
runs the REAL apnea/sepsis models on ONLY the seeded timeline (via source +
timeline_id filters) on its normal schedule — without shortening model windows
and without any SSH access during the presentation.

SAFETY (enforced here and by design):
  * Endpoints return HTTP 403 unless ENABLE_SCENARIO_TESTING=true OR
    DEMO_MODE_ENABLED=true.
  * These routes NEVER call the prevention manager, vibrators, SVS, or any
    actuator. They only seed raw data and set a context. SVS can still only be
    started by the system loop + normal prevention logic on a Medium/High
    apnea prediction. Sepsis never drives any actuator.
  * No Influx token, password, or secret is returned or logged.
"""

import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from backend import config
from backend.neoguard_config import cfg
from backend.control import system_state
from backend.dev_tools.seed_ml_patient_timelines import seed_timeline_case

logger = logging.getLogger(__name__)

router = APIRouter()


# Case → target ML models. Stable seeds a full baseline that both models can
# read; apnea/sepsis seed their targeted case only.
_CASE_TARGETS = {
    "s1": ["apnea", "sepsis"],
    "s2": ["apnea"],
    "s3": ["sepsis"],
}


def _demo_enabled() -> bool:
    """Demo endpoints are gated behind scenario-testing OR demo mode."""
    return bool(cfg.ENABLE_SCENARIO_TESTING or cfg.DEMO_MODE_ENABLED)


def _require_demo_enabled() -> None:
    if not _demo_enabled():
        raise HTTPException(
            status_code=403,
            detail=(
                "Committee demo mode is disabled. Set ENABLE_SCENARIO_TESTING=true "
                "or DEMO_MODE_ENABLED=true to use demo endpoints."
            ),
        )


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _status_payload() -> dict:
    """Build the /api/demo/status response from the active context (if any)."""
    ctx = system_state.get_active_demo_context()
    payload = {
        "enabled": _demo_enabled(),
        "active": bool(ctx),
        "context": None,
    }
    if ctx:
        payload["context"] = {
            "case_name": ctx["case_name"],
            "patient_id": ctx["patient_id"],
            "source": ctx["source"],
            "timeline_id": ctx["timeline_id"],
            "expires_at": _iso(ctx["expires_at"]),
            "remaining_sec": ctx["remaining_sec"],
            "target_models": ctx["target_models"],
        }
    return payload


def _seed_and_activate(case_name: str, message: str) -> dict:
    """
    Seed the raw timeline for `case_name` against the active PATIENT_ID and
    activate the demo context. Does NOT run predictions or touch actuators.
    """
    _require_demo_enabled()
    patient_id = config.PATIENT_ID
    source = cfg.DEMO_SOURCE_TAG
    target_models = _CASE_TARGETS[case_name]

    try:
        # allow_remote=True: on the Pi the loop and Influx are co-located; this
        # is already gated behind demo mode, so we don't block a non-local URL.
        seeded = seed_timeline_case(
            case_name=case_name,
            patient_id=patient_id,
            source=source,
            allow_remote=True,
        )
    except Exception as e:
        logger.error("[DEMO] Seeding failed for case %s: %s", case_name, e)
        raise HTTPException(status_code=500, detail=f"Failed to seed demo timeline: {e}")

    system_state.demo_context.activate(
        case_name=case_name,
        patient_id=seeded["patient_id"],
        source=seeded["source"],
        timeline_id=seeded["timeline_id"],
        target_models=target_models,
        ttl_sec=cfg.DEMO_CONTEXT_TTL_SEC,
    )

    logger.info(
        "[DEMO] Seeded case=%s patient=%s timeline=%s targets=%s points=%s",
        case_name, seeded["patient_id"], seeded["timeline_id"],
        target_models, seeded["points_written"],
    )

    return {
        "success": True,
        "message": message,
        "case_name": case_name,
        "patient_id": seeded["patient_id"],
        "source": seeded["source"],
        "timeline_id": seeded["timeline_id"],
        "target_models": target_models,
        "points_written": seeded["points_written"],
        "timeline_start": seeded["timeline_start"].isoformat(),
        "timeline_end": seeded["timeline_end"].isoformat(),
        "status": _status_payload(),
    }


@router.get("/api/demo/status")
def demo_status():
    """Report whether demo mode is enabled and the active demo context, if any."""
    return _status_payload()


@router.post("/api/demo/seed/stable")
def demo_seed_stable():
    """Seed an S1-style stable baseline for the active patient (apnea+sepsis)."""
    return _seed_and_activate(
        "s1",
        "Seeded stable demo. System loop will run predictions automatically.",
    )


@router.post("/api/demo/seed/apnea")
def demo_seed_apnea():
    """Seed an S2-style apnea progression for the active patient (apnea only)."""
    return _seed_and_activate(
        "s2",
        "Seeded apnea demo. Wait for the next system-loop apnea prediction.",
    )


@router.post("/api/demo/seed/sepsis")
def demo_seed_sepsis():
    """Seed an S3-style sepsis deterioration for the active patient (sepsis only)."""
    return _seed_and_activate(
        "s3",
        "Seeded sepsis demo. Wait for the next system-loop sepsis prediction.",
    )


@router.post("/api/demo/reset")
def demo_reset():
    """
    Clear the active demo context immediately, returning to live mode. Does not
    delete any data (no safe deletion utility is wired in); the system simply
    stops applying demo filters and resumes live-sensor predictions.
    """
    _require_demo_enabled()
    system_state.demo_context.clear()
    logger.info("[DEMO] Demo context reset — returning to live mode.")
    return {
        "success": True,
        "message": "Demo context cleared. System returned to live sensor mode.",
        "status": _status_payload(),
    }
