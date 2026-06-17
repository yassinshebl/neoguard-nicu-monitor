"""
NeoGuard Apnea Prevention State Machine (v2 — SVS + Rescue)
============================================================

Implements the apnea prevention and rescue vibration behaviour:

SVS (Smart Vibratory Stimulation) — Preventive:
  When the ML model predicts MEDIUM or HIGH apnea risk:
  1. Start SVS session on 4 motors (10 min default, stochastic pattern).
  2. During the session, vibrators alternate ON/OFF.
  3. Continue monitoring sensors and writing to InfluxDB.
  4. Do NOT restart the timer on repeated elevated predictions.
  5. After session completes, enter cooldown (5 min default).

Rescue Vibration — Reactive (triggered by confirmed apnea):
  1. Immediately STOP any active SVS session.
  2. Start rescue vibration on 1 motor (20 sec, constant high-frequency).
  3. After 20 seconds, stop rescue and recheck breathing.
  4. Priority: Detection ALWAYS overrides Prediction.

States:
  IDLE              → Waiting. Ready to accept trigger.
  SVS_ACTIVE        → SVS prevention session in progress.
  SVS_COOLDOWN      → Post-SVS cooldown. Cannot retrigger SVS.
  RESCUE_ACTIVE     → Rescue vibration in progress (confirmed apnea).
  EMERGENCY_STOPPED → Post-rescue / awaiting clinical acknowledgement.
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
    SVS_ACTIVE = "SVS_ACTIVE"
    SVS_COOLDOWN = "SVS_COOLDOWN"
    RESCUE_ACTIVE = "RESCUE_ACTIVE"
    EMERGENCY_STOPPED = "EMERGENCY_STOPPED"
    DISABLED = "DISABLED"

    # Backward compatibility aliases
    PREVENTION_ACTIVE = "SVS_ACTIVE"
    COOLDOWN = "SVS_COOLDOWN"


class ApneaPreventionManager:
    """
    Non-blocking state machine for the apnea prevention and rescue system.

    Designed to be polled periodically (e.g. every sensor cycle or
    every API request). Uses a configurable clock function so tests
    can inject fake time without waiting 10 real minutes.

    Args:
        actuator_driver: An ActuatorDriver instance (simulation or real).
        config: NeoGuardConfig instance.
        vibration_controller: Optional AudioSVSController (or compatible
            duck-typed object exposing start_prevention/stop_prevention/
            start_rescue/stop_rescue/stop_all) driving the MAX98357A + LRA
            mattress actuators.
        clock: A callable that returns the current time as a float
               (seconds since epoch). Defaults to time.time.
        on_event: Optional callback for logging events. Called with
                  (event_type: str, details: dict).
    """

    def __init__(
        self,
        actuator_driver,
        config,
        vibration_controller=None,
        clock: Optional[Callable[[], float]] = None,
        on_event: Optional[Callable] = None,
    ):
        import time as _time

        self._driver = actuator_driver
        self._cfg = config
        self._vibration_controller = vibration_controller
        self._clock = clock or _time.time
        self._on_event = on_event

        # State
        self._state: PreventionState = (
            PreventionState.DISABLED
            if not config.PREVENTION_ENABLED
            else PreventionState.IDLE
        )

        # SVS session tracking
        self._svs_start_time: Optional[float] = None
        self._svs_end_time: Optional[float] = None
        self._cooldown_start_time: Optional[float] = None
        self._cooldown_end_time: Optional[float] = None
        self._svs_vibration_active: bool = False
        self._trigger_risk_level: Optional[str] = None
        self._trigger_probability: Optional[float] = None

        # Rescue tracking
        self._rescue_start_time: Optional[float] = None
        self._rescue_end_time: Optional[float] = None
        self._rescue_active: bool = False

        # Ensure motors are OFF at init
        self._driver.set_vibrators(False)
        if self._vibration_controller:
            self._vibration_controller.stop_all()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_status(self) -> dict:
        """Return the current prevention system status for API exposure."""
        now = self._clock()

        svs_remaining = 0.0
        cooldown_remaining = 0.0
        rescue_remaining = 0.0

        if self._state == PreventionState.SVS_ACTIVE and self._svs_end_time:
            svs_remaining = max(0.0, self._svs_end_time - now)

        if self._state == PreventionState.SVS_COOLDOWN and self._cooldown_end_time:
            cooldown_remaining = max(0.0, self._cooldown_end_time - now)

        if self._state == PreventionState.RESCUE_ACTIVE and self._rescue_end_time:
            rescue_remaining = max(0.0, self._rescue_end_time - now)

        return {
            "prevention_state": self._state.value,
            "svs_active": self._svs_vibration_active,
            "rescue_active": self._rescue_active,
            "vibration_active": self._svs_vibration_active or self._rescue_active,
            "svs_remaining_sec": round(svs_remaining, 1),
            "cooldown_remaining_sec": round(cooldown_remaining, 1),
            "rescue_remaining_sec": round(rescue_remaining, 1),
            "trigger_risk_level": self._trigger_risk_level,
            "trigger_probability": self._trigger_probability,
        }

    @property
    def state(self) -> PreventionState:
        return self._state

    @property
    def vibration_active(self) -> bool:
        """True if any vibration (SVS or rescue) is currently running."""
        return self._svs_vibration_active or self._rescue_active

    @property
    def svs_active(self) -> bool:
        return self._svs_vibration_active

    @property
    def rescue_active(self) -> bool:
        return self._rescue_active

    def on_apnea_prediction(self, risk_level: str, probability: float) -> None:
        """
        Called when a new apnea ML prediction is received.

        Only starts a new SVS session if the risk is MEDIUM or HIGH
        and the system is currently IDLE (not already active or cooling down).
        Does NOT trigger during RESCUE_ACTIVE — rescue has priority.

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
            self._start_svs_session(level, probability)
        elif self._state == PreventionState.SVS_ACTIVE:
            # Do NOT restart the timer — just log that we got another prediction
            logger.info(
                f"[PREVENTION] Elevated prediction during active SVS session "
                f"(level={level}, prob={probability:.3f}) — timer NOT restarted"
            )
        elif self._state == PreventionState.SVS_COOLDOWN:
            logger.info(
                f"[PREVENTION] Elevated prediction during SVS cooldown "
                f"(level={level}, prob={probability:.3f}) — session NOT restarted"
            )
        elif self._state == PreventionState.RESCUE_ACTIVE:
            logger.info(
                f"[PREVENTION] Elevated prediction during RESCUE — ignored "
                f"(level={level}, prob={probability:.3f})"
            )
        elif self._state == PreventionState.DISABLED:
            logger.info("[PREVENTION] Prevention is DISABLED — ignoring trigger")

    def on_confirmed_apnea(self) -> None:
        """
        Called when a confirmed apnea event is detected.
        Priority rule: Immediately stops SVS and starts RESCUE.
        """
        logger.warning("[PREVENTION] CONFIRMED APNEA — priority override")

        # Step 1: Stop any active SVS
        if self._state == PreventionState.SVS_ACTIVE:
            self._stop_svs()
            self._emit_event("SVS_SESSION_CANCELLED", {
                "reason": "confirmed_apnea_override",
            })

        # Step 2: Start rescue vibration
        self._start_rescue()

    def on_rescue_recheck(self, breathing_restored: bool) -> None:
        """
        Called after rescue vibration completes and breathing is rechecked.

        Args:
            breathing_restored: True if the infant resumed breathing.
        """
        if breathing_restored:
            logger.info("[PREVENTION] Breathing restored after rescue — returning to IDLE")
            self._state = PreventionState.IDLE
            self._trigger_risk_level = None
            self._trigger_probability = None
            self._emit_event("RESCUE_BREATHING_RESTORED", {})
        else:
            logger.warning("[PREVENTION] Breathing NOT restored after rescue — EMERGENCY_STOPPED")
            self._state = PreventionState.EMERGENCY_STOPPED
            self._emit_event("RESCUE_BREATHING_NOT_RESTORED", {
                "message": "Immediate clinical intervention required",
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

        if self._state == PreventionState.SVS_ACTIVE:
            self._tick_svs_session(now)
        elif self._state == PreventionState.SVS_COOLDOWN:
            self._tick_cooldown(now)
        elif self._state == PreventionState.RESCUE_ACTIVE:
            self._tick_rescue(now)

    def disable(self) -> None:
        """Disable the prevention system. Stops any active session."""
        if self._state == PreventionState.SVS_ACTIVE:
            self._stop_svs()
            self._emit_event("SVS_SESSION_CANCELLED", {"reason": "disabled"})
        elif self._state == PreventionState.RESCUE_ACTIVE:
            self._stop_rescue()
            self._emit_event("RESCUE_CANCELLED", {"reason": "disabled"})
        self._state = PreventionState.DISABLED
        logger.info("[PREVENTION] Prevention system DISABLED")

    def enable(self) -> None:
        """Re-enable the prevention system."""
        if self._state == PreventionState.DISABLED:
            self._state = PreventionState.IDLE
            logger.info("[PREVENTION] Prevention system ENABLED")

    # ------------------------------------------------------------------
    # SVS Internal Methods
    # ------------------------------------------------------------------

    def _start_svs_session(self, risk_level: str, probability: float) -> None:
        """Begin a new SVS prevention session."""
        now = self._clock()

        self._state = PreventionState.SVS_ACTIVE
        self._svs_start_time = now
        self._svs_end_time = now + self._cfg.PREVENTION_SESSION_DURATION_SEC
        self._trigger_risk_level = risk_level
        self._trigger_probability = probability

        logger.info(
            f"[PREVENTION] SVS Session STARTED (trigger: {risk_level}, "
            f"prob={probability:.3f}, duration={self._cfg.PREVENTION_SESSION_DURATION_SEC}s)"
        )

        self._emit_event("SVS_SESSION_STARTED", {
            "risk_level": risk_level,
            "probability": probability,
            "session_duration_sec": self._cfg.PREVENTION_SESSION_DURATION_SEC,
        })

        # Start first vibration ON cycle
        self._svs_vibration_active = True
        self._driver.set_vibrators(True)
        if self._vibration_controller:
            self._vibration_controller.start_prevention()
        self._emit_event("SVS_VIBRATION_ON", {})

    def _tick_svs_session(self, now: float) -> None:
        """Advance the SVS session: check expiry, toggle vibration."""
        if self._svs_end_time and now >= self._svs_end_time:
            self._complete_svs_session()
            return

        # Determine vibration phase within the ON/OFF cycle
        assert self._svs_start_time is not None
        elapsed_in_session = now - self._svs_start_time
        cycle_duration = self._cfg.VIBRATION_ON_SEC + self._cfg.VIBRATION_OFF_SEC

        if cycle_duration <= 0:
            return

        position_in_cycle = elapsed_in_session % cycle_duration
        should_be_on = position_in_cycle < self._cfg.VIBRATION_ON_SEC

        if should_be_on and not self._svs_vibration_active:
            self._svs_vibration_active = True
            self._driver.set_vibrators(True)
            if self._vibration_controller:
                self._vibration_controller.start_prevention()
            self._emit_event("SVS_VIBRATION_ON", {})
        elif not should_be_on and self._svs_vibration_active:
            self._svs_vibration_active = False
            self._driver.set_vibrators(False)
            if self._vibration_controller:
                self._vibration_controller.stop_prevention()
            self._emit_event("SVS_VIBRATION_OFF", {})

    def _complete_svs_session(self) -> None:
        """Called when the SVS session timer expires."""
        self._stop_svs()

        logger.info("[PREVENTION] SVS Session COMPLETED — entering cooldown")

        self._emit_event("SVS_SESSION_COMPLETED", {
            "session_duration_sec": self._cfg.PREVENTION_SESSION_DURATION_SEC,
        })

        now = self._clock()
        self._state = PreventionState.SVS_COOLDOWN
        self._cooldown_start_time = now
        self._cooldown_end_time = now + self._cfg.PREVENTION_COOLDOWN_SEC

        self._emit_event("SVS_COOLDOWN_STARTED", {
            "cooldown_duration_sec": self._cfg.PREVENTION_COOLDOWN_SEC,
        })

    def _stop_svs(self) -> None:
        """Stop SVS vibration and reset SVS state vars."""
        self._svs_vibration_active = False
        self._driver.set_vibrators(False)
        if self._vibration_controller:
            self._vibration_controller.stop_prevention()
        self._svs_start_time = None
        self._svs_end_time = None

    def _tick_cooldown(self, now: float) -> None:
        """Check if SVS cooldown has expired."""
        if self._cooldown_end_time and now >= self._cooldown_end_time:
            logger.info("[PREVENTION] SVS Cooldown COMPLETED — returning to IDLE")
            self._state = PreventionState.IDLE
            self._cooldown_start_time = None
            self._cooldown_end_time = None
            self._trigger_risk_level = None
            self._trigger_probability = None

            self._emit_event("SVS_COOLDOWN_COMPLETED", {})

    # ------------------------------------------------------------------
    # Rescue Internal Methods
    # ------------------------------------------------------------------

    def _start_rescue(self) -> None:
        """Begin rescue vibration (confirmed apnea response)."""
        now = self._clock()

        self._state = PreventionState.RESCUE_ACTIVE
        self._rescue_start_time = now
        self._rescue_end_time = now + self._cfg.RESCUE_VIBRATION_DURATION_SEC
        self._rescue_active = True

        # Activate rescue motor
        self._driver.set_vibrators(True)
        if self._vibration_controller:
            self._vibration_controller.start_rescue()

        logger.warning(
            f"[PREVENTION] RESCUE vibration STARTED "
            f"(duration={self._cfg.RESCUE_VIBRATION_DURATION_SEC}s)"
        )

        self._emit_event("RESCUE_STARTED", {
            "rescue_duration_sec": self._cfg.RESCUE_VIBRATION_DURATION_SEC,
            "reason": "confirmed_apnea",
        })

    def _tick_rescue(self, now: float) -> None:
        """Check if rescue vibration timer has expired."""
        if self._rescue_end_time and now >= self._rescue_end_time:
            self._stop_rescue()

            logger.info("[PREVENTION] RESCUE vibration COMPLETED — awaiting recheck")

            self._emit_event("RESCUE_COMPLETED", {
                "duration_sec": self._cfg.RESCUE_VIBRATION_DURATION_SEC,
            })

            # After rescue, enter EMERGENCY_STOPPED awaiting recheck/acknowledgement
            self._state = PreventionState.EMERGENCY_STOPPED
            self._emit_event("RESCUE_RECHECK_NEEDED", {
                "message": "Rescue vibration completed. Recheck breathing status.",
            })

    def _stop_rescue(self) -> None:
        """Stop rescue vibration and reset rescue state vars."""
        self._rescue_active = False
        self._driver.set_vibrators(False)
        if self._vibration_controller:
            self._vibration_controller.stop_rescue()
        self._rescue_start_time = None
        self._rescue_end_time = None

    # ------------------------------------------------------------------
    # Event Emission
    # ------------------------------------------------------------------

    def _emit_event(self, event_type: str, details: dict) -> None:
        """Emit an event for logging and InfluxDB integration."""
        if self._on_event:
            try:
                self._on_event(event_type, details)
            except Exception as e:
                logger.error(f"[PREVENTION] Event callback error: {e}")
