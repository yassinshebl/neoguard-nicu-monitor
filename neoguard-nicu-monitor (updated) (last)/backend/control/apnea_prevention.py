"""
NeoGuard Apnea Prevention State Machine
=========================================

Implements the core apnea prevention behaviour:

When the ML model predicts MEDIUM or HIGH apnea risk:
  1. Start a preventive mattress-vibration session (10 min default).
  2. During the session, vibrators alternate ON/OFF.
  3. Continue monitoring sensors and writing to InfluxDB.
  4. Do NOT restart the timer on repeated elevated predictions.
  5. After session completes, enter cooldown.

If a CONFIRMED apnea event is detected:
  - Stop vibration immediately.
  - Enter EMERGENCY_STOPPED state.

States:
  IDLE              → Waiting. Ready to accept trigger.
  PREVENTION_ACTIVE → Vibrating session in progress.
  COOLDOWN          → Post-session cooldown. Cannot retrigger.
  EMERGENCY_STOPPED → Confirmed apnea stopped the session.
  DISABLED          → Prevention system is disabled by config.

This module is non-blocking. It uses a time-checking approach
(poll-based) rather than background threads, so it integrates
cleanly with the FastAPI request cycle and test harnesses that
use fake/accelerated clocks.
"""

import logging
from enum import Enum
from typing import Optional, Callable

logger = logging.getLogger(__name__)


class PreventionState(str, Enum):
    IDLE = "IDLE"
    PREVENTION_ACTIVE = "PREVENTION_ACTIVE"
    COOLDOWN = "COOLDOWN"
    EMERGENCY_STOPPED = "EMERGENCY_STOPPED"
    DISABLED = "DISABLED"


class ApneaPreventionManager:
    """
    Non-blocking state machine for the apnea prevention system.

    Designed to be polled periodically (e.g. every sensor cycle or
    every API request). Uses a configurable clock function so tests
    can inject fake time without waiting 10 real minutes.

    Args:
        actuator_driver: An ActuatorDriver instance (simulation or real).
        config: NeoGuardConfig instance.
        clock: A callable that returns the current time as a float
               (seconds since epoch). Defaults to time.time.
        on_event: Optional callback for logging events. Called with
                  (event_type: str, details: dict).
    """

    def __init__(
        self,
        actuator_driver,
        config,
        clock: Optional[Callable[[], float]] = None,
        on_event: Optional[Callable] = None,
    ):
        import time as _time

        self._driver = actuator_driver
        self._cfg = config
        self._clock = clock or _time.time
        self._on_event = on_event

        # State
        self._state: PreventionState = (
            PreventionState.DISABLED
            if not config.PREVENTION_ENABLED
            else PreventionState.IDLE
        )

        # Session tracking
        self._session_start_time: Optional[float] = None
        self._session_end_time: Optional[float] = None
        self._cooldown_start_time: Optional[float] = None
        self._cooldown_end_time: Optional[float] = None
        self._vibration_active: bool = False
        self._trigger_risk_level: Optional[str] = None
        self._trigger_probability: Optional[float] = None

        # Ensure vibrators are OFF at init
        self._driver.set_vibrators(False)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_status(self) -> dict:
        """Return the current prevention system status for API exposure."""
        now = self._clock()

        session_remaining = 0.0
        cooldown_remaining = 0.0

        if self._state == PreventionState.PREVENTION_ACTIVE and self._session_end_time:
            session_remaining = max(0.0, self._session_end_time - now)

        if self._state == PreventionState.COOLDOWN and self._cooldown_end_time:
            cooldown_remaining = max(0.0, self._cooldown_end_time - now)

        return {
            "prevention_state": self._state.value,
            "vibration_active": self._vibration_active,
            "session_remaining_sec": round(session_remaining, 1),
            "cooldown_remaining_sec": round(cooldown_remaining, 1),
            "trigger_risk_level": self._trigger_risk_level,
            "trigger_probability": self._trigger_probability,
        }

    @property
    def state(self) -> PreventionState:
        return self._state

    @property
    def vibration_active(self) -> bool:
        return self._vibration_active

    def on_apnea_prediction(self, risk_level: str, probability: float) -> None:
        """
        Called when a new apnea ML prediction is received.

        Only starts a new session if the risk is MEDIUM or HIGH
        and the system is currently IDLE (not already active or cooling down).

        Args:
            risk_level: "low", "medium", or "high" (case-insensitive).
            probability: The model's apnea probability (0.0 to 1.0).
        """
        level = risk_level.lower()

        # Classify risk using configured thresholds
        if probability >= self._cfg.APNEA_HIGH_RISK_THRESHOLD:
            level = "high"
        elif probability >= self._cfg.APNEA_MEDIUM_RISK_THRESHOLD:
            level = "medium"
        else:
            level = "low"

        if level == "low":
            self._emit_event("APNEA_RISK_LOW", {
                "probability": probability,
                "risk_level": level,
            })
            return

        # Medium or High risk
        event_type = "APNEA_RISK_HIGH" if level == "high" else "APNEA_RISK_MEDIUM"
        self._emit_event(event_type, {
            "probability": probability,
            "risk_level": level,
        })

        if self._state == PreventionState.IDLE:
            self._start_session(level, probability)
        elif self._state == PreventionState.PREVENTION_ACTIVE:
            # Do NOT restart the timer — just log that we got another prediction
            logger.info(
                f"[PREVENTION] Elevated prediction during active session "
                f"(level={level}, prob={probability:.3f}) — timer NOT restarted"
            )
        elif self._state == PreventionState.COOLDOWN:
            logger.info(
                f"[PREVENTION] Elevated prediction during cooldown "
                f"(level={level}, prob={probability:.3f}) — session NOT restarted"
            )
        elif self._state == PreventionState.DISABLED:
            logger.info("[PREVENTION] Prevention is DISABLED — ignoring trigger")

    def on_confirmed_apnea(self) -> None:
        """
        Called when a confirmed apnea event is detected.
        Immediately stops vibration and enters EMERGENCY_STOPPED.
        """
        logger.warning("[PREVENTION] CONFIRMED APNEA — stopping vibration immediately")

        self._vibration_active = False
        self._driver.set_vibrators(False)

        self._state = PreventionState.EMERGENCY_STOPPED
        self._session_start_time = None
        self._session_end_time = None

        self._emit_event("PREVENTION_SESSION_CANCELLED", {
            "reason": "confirmed_apnea",
        })

    def acknowledge_emergency(self) -> None:
        """
        Called when a caregiver acknowledges the emergency.
        Resets the prevention system back to IDLE.
        """
        if self._state == PreventionState.EMERGENCY_STOPPED:
            logger.info("[PREVENTION] Emergency acknowledged — returning to IDLE")
            self._state = PreventionState.IDLE
            self._trigger_risk_level = None
            self._trigger_probability = None

    def tick(self) -> None:
        """
        Must be called periodically (e.g. every sensor cycle).
        Advances the state machine based on elapsed time.
        """
        now = self._clock()

        if self._state == PreventionState.PREVENTION_ACTIVE:
            self._tick_session(now)
        elif self._state == PreventionState.COOLDOWN:
            self._tick_cooldown(now)

    def disable(self) -> None:
        """Disable the prevention system. Stops any active session."""
        if self._state == PreventionState.PREVENTION_ACTIVE:
            self._vibration_active = False
            self._driver.set_vibrators(False)
            self._emit_event("PREVENTION_SESSION_CANCELLED", {
                "reason": "disabled",
            })
        self._state = PreventionState.DISABLED
        logger.info("[PREVENTION] Prevention system DISABLED")

    def enable(self) -> None:
        """Re-enable the prevention system."""
        if self._state == PreventionState.DISABLED:
            self._state = PreventionState.IDLE
            logger.info("[PREVENTION] Prevention system ENABLED")

    # ------------------------------------------------------------------
    # Internal Methods
    # ------------------------------------------------------------------

    def _start_session(self, risk_level: str, probability: float) -> None:
        """Begin a new prevention session."""
        now = self._clock()

        self._state = PreventionState.PREVENTION_ACTIVE
        self._session_start_time = now
        self._session_end_time = now + self._cfg.PREVENTION_SESSION_DURATION_SEC
        self._trigger_risk_level = risk_level
        self._trigger_probability = probability

        logger.info(
            f"[PREVENTION] Session STARTED (trigger: {risk_level}, "
            f"prob={probability:.3f}, duration={self._cfg.PREVENTION_SESSION_DURATION_SEC}s)"
        )

        self._emit_event("PREVENTION_SESSION_STARTED", {
            "risk_level": risk_level,
            "probability": probability,
            "session_duration_sec": self._cfg.PREVENTION_SESSION_DURATION_SEC,
        })

        # Start first vibration ON cycle
        self._vibration_active = True
        self._driver.set_vibrators(True)
        self._emit_event("VIBRATION_ON", {})

    def _tick_session(self, now: float) -> None:
        """Advance the session: check expiry, toggle vibration."""
        if self._session_end_time and now >= self._session_end_time:
            self._complete_session()
            return

        # Determine vibration phase within the ON/OFF cycle
        assert self._session_start_time is not None
        elapsed_in_session = now - self._session_start_time
        cycle_duration = self._cfg.VIBRATION_ON_SEC + self._cfg.VIBRATION_OFF_SEC

        if cycle_duration <= 0:
            return

        position_in_cycle = elapsed_in_session % cycle_duration
        should_be_on = position_in_cycle < self._cfg.VIBRATION_ON_SEC

        if should_be_on and not self._vibration_active:
            self._vibration_active = True
            self._driver.set_vibrators(True)
            self._emit_event("VIBRATION_ON", {})
        elif not should_be_on and self._vibration_active:
            self._vibration_active = False
            self._driver.set_vibrators(False)
            self._emit_event("VIBRATION_OFF", {})

    def _complete_session(self) -> None:
        """Called when the session timer expires."""
        self._vibration_active = False
        self._driver.set_vibrators(False)

        logger.info("[PREVENTION] Session COMPLETED — entering cooldown")

        self._emit_event("PREVENTION_SESSION_COMPLETED", {
            "session_duration_sec": self._cfg.PREVENTION_SESSION_DURATION_SEC,
        })

        now = self._clock()
        self._state = PreventionState.COOLDOWN
        self._cooldown_start_time = now
        self._cooldown_end_time = now + self._cfg.PREVENTION_COOLDOWN_SEC
        self._session_start_time = None
        self._session_end_time = None

        self._emit_event("PREVENTION_COOLDOWN_STARTED", {
            "cooldown_duration_sec": self._cfg.PREVENTION_COOLDOWN_SEC,
        })

    def _tick_cooldown(self, now: float) -> None:
        """Check if cooldown has expired."""
        if self._cooldown_end_time and now >= self._cooldown_end_time:
            logger.info("[PREVENTION] Cooldown COMPLETED — returning to IDLE")
            self._state = PreventionState.IDLE
            self._cooldown_start_time = None
            self._cooldown_end_time = None
            self._trigger_risk_level = None
            self._trigger_probability = None

            self._emit_event("PREVENTION_COOLDOWN_COMPLETED", {})

    def _emit_event(self, event_type: str, details: dict) -> None:
        """Emit an event for logging and InfluxDB integration."""
        if self._on_event:
            try:
                self._on_event(event_type, details)
            except Exception as e:
                logger.error(f"[PREVENTION] Event callback error: {e}")
