"""
NeoGuard Apnea Prevention State Machine (v3 — SVS + Termination)
==================================================================

Implements the apnea prevention and termination behaviour:

SVS (Smart Vibratory Stimulation) — PREVENTIVE:
  When the ML model predicts MEDIUM or HIGH apnea risk:
  1. Start SVS session on 4 LRA actuators (10 min default, stochastic pattern).
  2. During the session, vibrators alternate ON/OFF.
  3. Continue monitoring sensors and writing to InfluxDB.
  4. Do NOT restart the timer on repeated elevated predictions.
  5. After session completes, enter cooldown (5 min default).
  Driven by AudioSVSController (pi_services/svs/audio_svs_controller.py).
  SVS is NEVER used for confirmed apnea.

Termination — REACTIVE (triggered by CONFIRMED apnea, i.e. rule-based
detection, not prediction):
  1. Immediately STOP any active SVS session — SVS and termination never
     run at the same time.
  2. Start a short fixed-frequency termination burst (default 4s @ 250Hz).
  3. After the burst, stop and recheck breathing.
  4. Priority: Detection ALWAYS overrides Prediction.
  Driven by TerminationActuatorController
  (pi_services/termination/termination_actuator_controller.py) — a
  physically/logically separate actuator path from SVS, NOT "SVS at a
  stronger amplitude".

States (state names kept as RESCUE_* for frontend/API/test backward
compatibility — they now represent the TERMINATION phase, not an SVS
rescue):
  IDLE              → Waiting. Ready to accept trigger.
  SVS_ACTIVE        → SVS prevention session in progress.
  SVS_COOLDOWN      → Post-SVS cooldown. Cannot retrigger SVS.
  RESCUE_ACTIVE     → Termination burst in progress (confirmed apnea).
  EMERGENCY_STOPPED → Post-termination / awaiting clinical acknowledgement.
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
            stop_all) driving the MAX98357A + LRA prevention actuators.
            Used ONLY for SVS prevention, never for confirmed apnea.
        termination_controller: Optional TerminationActuatorController (or
            compatible duck-typed object exposing start_termination/
            stop_termination/stop_all) driving the confirmed-apnea
            termination burst. Used ONLY for confirmed apnea, never for SVS.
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
        termination_controller=None,
        clock: Optional[Callable[[], float]] = None,
        on_event: Optional[Callable] = None,
    ):
        import time as _time

        self._driver = actuator_driver
        self._cfg = config
        self._vibration_controller = vibration_controller
        self._termination_controller = termination_controller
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

        # Rescue (termination) tracking
        self._rescue_start_time: Optional[float] = None
        self._rescue_end_time: Optional[float] = None
        self._rescue_active: bool = False
        # Set False whenever a fresh EMERGENCY_STOPPED episode begins (see
        # _tick_rescue). Prevents on_rescue_recheck() from re-emitting
        # RESCUE_BREATHING_NOT_RESTORED on every loop tick while apnea is
        # still ongoing — it should fire once per episode, not every 3s.
        self._recheck_failed_logged: bool = False

        # Ensure motors are OFF at init
        self._driver.set_vibrators(False)
        if self._vibration_controller:
            self._vibration_controller.stop_all()
        if self._termination_controller:
            self._termination_controller.stop_all()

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
            "termination_active": self._rescue_active,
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
        """True if SVS prevention or the termination burst is currently running."""
        return self._svs_vibration_active or self._rescue_active

    @property
    def svs_active(self) -> bool:
        return self._svs_vibration_active

    @property
    def rescue_active(self) -> bool:
        """Kept for backward compatibility — see termination_active."""
        return self._rescue_active

    @property
    def termination_active(self) -> bool:
        """True if the confirmed-apnea termination burst is currently running."""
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
        Called when a confirmed apnea event is detected (rule-based
        detection, NOT a risk prediction).

        Priority rule: Immediately stops SVS prevention (if active) and
        starts the TERMINATION burst via TerminationActuatorController.
        SVS and termination are mutually exclusive — they never run together.
        """
        logger.warning("[PREVENTION] CONFIRMED APNEA — priority override")

        # Step 1: Stop any active SVS prevention
        if self._state == PreventionState.SVS_ACTIVE:
            self._stop_svs()
            self._emit_event("SVS_SESSION_CANCELLED", {
                "reason": "confirmed_apnea_override",
            })

        # Step 2: Start termination burst
        self._start_rescue()

    def on_rescue_recheck(self, breathing_restored: bool) -> None:
        """
        Called after the termination burst completes and breathing is
        rechecked — automatically, every control-loop tick, while the
        system is EMERGENCY_STOPPED (see backend/control/system_loop.py).
        A caregiver clicking "Acknowledge" is NOT required for this
        automatic recovery; manual acknowledge_emergency() still exists as
        an additional/manual path.

        Idempotent: if breathing_restored is False and the system is
        already EMERGENCY_STOPPED, this is a deliberate no-op (no duplicate
        event/log spam on every tick) — clinical attention is still required.

        Args:
            breathing_restored: True if the infant resumed breathing.
        """
        if breathing_restored:
            if self._state == PreventionState.EMERGENCY_STOPPED:
                logger.info("[PREVENTION] Breathing restored — automatically returning to IDLE")
                self._state = PreventionState.IDLE
                self._trigger_risk_level = None
                self._trigger_probability = None
                self._recheck_failed_logged = False
                self._emit_event("RESCUE_BREATHING_RESTORED", {})
        else:
            if self._state != PreventionState.EMERGENCY_STOPPED or self._recheck_failed_logged:
                # Either not in a recheck-eligible state, or we already logged
                # this episode's failed recheck — avoid spamming the same
                # event/InfluxDB write on every 3s loop tick.
                return
            self._recheck_failed_logged = True
            logger.warning("[PREVENTION] Breathing NOT restored after termination — EMERGENCY_STOPPED")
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
    # Termination Internal Methods (confirmed apnea — NOT SVS)
    # ------------------------------------------------------------------

    def _start_rescue(self) -> None:
        """
        Begin the termination burst (confirmed apnea response).

        Named _start_rescue for backward compatibility with the RESCUE_*
        state names, but this drives TerminationActuatorController, not
        AudioSVSController.
        """
        now = self._clock()

        self._state = PreventionState.RESCUE_ACTIVE
        self._rescue_start_time = now
        self._rescue_end_time = now + self._cfg.TERMINATION_DURATION_SEC
        self._rescue_active = True

        # Activate termination actuator (driver flag kept for dashboard
        # compatibility — it does not itself drive any hardware here).
        self._driver.set_vibrators(True)
        if self._termination_controller:
            self._termination_controller.start_termination()

        logger.warning(
            f"[PREVENTION] TERMINATION burst STARTED "
            f"(duration={self._cfg.TERMINATION_DURATION_SEC}s)"
        )

        self._emit_event("RESCUE_STARTED", {
            "rescue_duration_sec": self._cfg.TERMINATION_DURATION_SEC,
            "reason": "confirmed_apnea",
        })

    def _tick_rescue(self, now: float) -> None:
        """Check if the termination burst timer has expired."""
        if self._rescue_end_time and now >= self._rescue_end_time:
            self._stop_rescue()

            logger.info("[PREVENTION] TERMINATION burst COMPLETED — awaiting recheck")

            self._emit_event("RESCUE_COMPLETED", {
                "duration_sec": self._cfg.TERMINATION_DURATION_SEC,
            })

            # After termination, enter EMERGENCY_STOPPED awaiting recheck/acknowledgement
            self._state = PreventionState.EMERGENCY_STOPPED
            self._recheck_failed_logged = False  # fresh episode — allow one log/event
            self._emit_event("RESCUE_RECHECK_NEEDED", {
                "message": "Termination burst completed. Recheck breathing status.",
            })

    def _stop_rescue(self) -> None:
        """Stop the termination burst and reset its state vars."""
        self._rescue_active = False
        self._driver.set_vibrators(False)
        if self._termination_controller:
            self._termination_controller.stop_termination()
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
