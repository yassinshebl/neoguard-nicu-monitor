"""
NeoGuard Humidity Monitor & Humidifier Controller
==================================================

Monitors the incubator air humidity, classifying status and raising alarms
when levels cross thresholds. Controls the humidifier relay via the actuator
driver using hysteresis logic.

Hysteresis:
  - Humidifier turns ON  when humidity drops below HUMIDIFIER_ON_BELOW_PCT (40%)
  - Humidifier turns OFF when humidity rises above HUMIDIFIER_OFF_ABOVE_PCT (60%)
  - In the deadband (40%–60%), the humidifier maintains its current state.
"""

import logging
from typing import Optional, Dict, Any
from backend.neoguard_config import NeoGuardConfig

logger = logging.getLogger(__name__)


class HumidityMonitor:
    """
    Monitors relative humidity inside the incubator and controls the
    humidifier relay via the actuator driver with hysteresis.
    """

    def __init__(self, config: NeoGuardConfig, actuator_driver=None):
        """
        Args:
            config: NeoGuardConfig instance with humidity thresholds.
            actuator_driver: Optional ActuatorDriver. If provided, the
                humidifier relay will be controlled. If None, monitoring only.
        """
        self._cfg = config
        self._driver = actuator_driver
        self._humidifier_state: bool = False
        self._latest_status = {
            "humidity_pct": None,
            "humidity_status": "Normal",
            "alarm_active": False,
            "humidifier_active": False,
            "recommended_action": "Humidity monitor initializing...",
        }

    def process_humidity(self, humidity: Optional[float]) -> Dict[str, Any]:
        """
        Process the current humidity sensor reading, determine warning status,
        control the humidifier relay, and return a status report.

        Args:
            humidity: Current relative humidity percentage (0.0 to 100.0).
        """
        # 1. Determine monitoring status
        if humidity is None:
            status = "Error"
            alarm_active = True
            rec_action = "CRITICAL: Humidity sensor data is missing/stale! Humidifier disabled."
        elif humidity < self._cfg.HUMIDITY_LOW_THRESHOLD:  # default 40.0
            status = "Warning Low"
            alarm_active = True
            rec_action = "WARNING: Low incubator humidity. Review water reservoir."
        elif humidity > self._cfg.HUMIDITY_HIGH_THRESHOLD:  # default 70.0
            status = "Warning High"
            alarm_active = True
            rec_action = "WARNING: Elevated incubator humidity."
        else:
            status = "Normal"
            alarm_active = False
            rec_action = "Incubator humidity stable. Normal operation."

        # 2. Humidifier actuator control (hysteresis)
        if self._driver is not None:
            if humidity is None:
                next_humidifier = False
            elif humidity <= self._cfg.HUMIDIFIER_ON_BELOW_PCT:  # default 40.0
                next_humidifier = True
            elif humidity >= self._cfg.HUMIDIFIER_OFF_ABOVE_PCT:  # default 60.0
                next_humidifier = False
            else:
                # Deadband — maintain current state
                next_humidifier = self._humidifier_state

            if next_humidifier != self._humidifier_state:
                self._humidifier_state = next_humidifier
                self._driver.set_humidifier(next_humidifier)
                action = "ON" if next_humidifier else "OFF"
                logger.info(f"[HUMIDITY] Humidifier → {action} (humidity={humidity if humidity is not None else 'None'})")

        self._latest_status = {
            "humidity_pct": humidity,
            "humidity_status": status,
            "alarm_active": alarm_active,
            "humidifier_active": self._humidifier_state,
            "recommended_action": rec_action,
        }
        return self._latest_status

    def get_status(self) -> Dict[str, Any]:
        """
        Return the current humidity status snapshot WITHOUT side effects.

        This is a READ-ONLY method safe for use in GET endpoints.
        It reports the last known humidifier state and cached status
        without invoking actuator control logic.
        """
        status = dict(self._latest_status)
        status["humidifier_active"] = self._humidifier_state
        return status

    @property
    def humidifier_active(self) -> bool:
        """Whether the humidifier relay is currently ON."""
        return self._humidifier_state
