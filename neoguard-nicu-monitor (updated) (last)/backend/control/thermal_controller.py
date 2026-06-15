"""
NeoGuard Thermal Controller
===========================

Controls the incubator heater and fan using hysteresis logic, post-heater run
fan timers, and safety overrides based on temperature sensor readings.
"""

import logging
from typing import Optional, Dict, Any
from backend.neoguard_config import NeoGuardConfig

logger = logging.getLogger(__name__)


class ThermalController:
    """
    Manages incubator temperature by controlling the heater and circulation fan,
    guaranteeing safe physical operation and hysteresis limits.
    """

    def __init__(self, actuator_driver, config: NeoGuardConfig, clock=None):
        import time as _time

        self._driver = actuator_driver
        self._cfg = config
        self._clock = clock or _time.time

        self._heater_state: bool = False
        self._fan_state: bool = False
        self._last_heater_off_time: Optional[float] = None

        self._latest_status = {
            "temperature_c": None,
            "temperature_status": "Normal",
            "heater_active": False,
            "fan_active": False,
            "post_run_active": False,
            "post_run_remaining_sec": 0.0,
            "alarm_active": False,
            "buzzer_active": False,
            "recommended_action": "Thermal controller initializing...",
        }

        # Guarantee safe startup: heater and fan are OFF
        self._driver.set_heater(False)
        self._driver.set_fan(False)
        self._driver.set_buzzer(False)

    def process_temperature(
        self, timestamp: float, temperature: Optional[float]
    ) -> Dict[str, Any]:
        """
        Process the current temperature, update heater and fan states, and return
        a status report.

        Args:
            timestamp: The timestamp of the current sample.
            temperature: Current incubator temperature in °C.
        """
        # 1. Determine warning/critical alert status
        if temperature is None:
            temperature_status = "Error"
            alarm_active = True
            rec_action = "CRITICAL: Temperature sensor data is missing/stale! Heater disabled."
        elif temperature >= self._cfg.CRITICAL_HIGH_TEMP_C:  # default 38.0
            temperature_status = "Critical High"
            alarm_active = True
            rec_action = "CRITICAL: Incubator air temperature exceeds safe limits! Heater disabled."
        elif temperature >= self._cfg.HIGH_TEMP_WARNING_C:  # default 37.5
            temperature_status = "Warning High"
            alarm_active = True
            rec_action = "WARNING: Elevated air temperature inside incubator."
        elif temperature < self._cfg.LOW_TEMP_WARNING_C:  # default 35.5
            temperature_status = "Warning Low"
            alarm_active = True
            rec_action = "WARNING: Low air temperature inside incubator. Heater active."
        else:
            temperature_status = "Normal"
            alarm_active = False
            rec_action = "Incubator temperature stable. Normal operation."

        # 2. Determine next heater state (hysteresis)
        if temperature is None:
            next_heater = False  # Safe fallback
        elif temperature >= self._cfg.CRITICAL_HIGH_TEMP_C:
            next_heater = False  # Critical override
        elif temperature >= self._cfg.HEATER_OFF_ABOVE_C:  # default 36.7
            next_heater = False
        elif temperature <= self._cfg.HEATER_ON_BELOW_C:  # default 36.2
            next_heater = True
        else:
            next_heater = self._heater_state  # Hysteresis deadband

        # Handle heater transitions and update driver
        if self._heater_state and not next_heater:
            self._last_heater_off_time = timestamp

        self._heater_state = next_heater
        self._driver.set_heater(self._heater_state)

        # 3. Determine next fan state
        post_run_active = False
        post_run_remaining = 0.0

        if self._heater_state:
            next_fan = True
        elif self._last_heater_off_time is not None:
            elapsed = timestamp - self._last_heater_off_time
            limit = self._cfg.FAN_POST_HEATER_RUN_SEC  # default 30s
            if 0 <= elapsed < limit:
                next_fan = True
                post_run_active = True
                post_run_remaining = limit - elapsed
            else:
                next_fan = False
        else:
            next_fan = False

        self._fan_state = next_fan
        self._driver.set_fan(self._fan_state)

        # 4. Control buzzer based on alarm status
        self._driver.set_buzzer(alarm_active)

        self._latest_status = {
            "temperature_c": temperature,
            "temperature_status": temperature_status,
            "heater_active": self._heater_state,
            "fan_active": self._fan_state,
            "post_run_active": post_run_active,
            "post_run_remaining_sec": round(post_run_remaining, 1),
            "alarm_active": alarm_active,
            "buzzer_active": alarm_active,
            "recommended_action": rec_action,
        }
        return self._latest_status

    def get_status(self) -> Dict[str, Any]:
        """Return the current status snapshot."""
        now = self._clock()
        post_run_active = False
        post_run_remaining = 0.0

        if not self._heater_state and self._last_heater_off_time is not None:
            elapsed = now - self._last_heater_off_time
            limit = self._cfg.FAN_POST_HEATER_RUN_SEC
            if 0 <= elapsed < limit:
                post_run_active = True
                post_run_remaining = limit - elapsed

        status = dict(self._latest_status)
        status.update({
            "heater_active": self._heater_state,
            "fan_active": self._fan_state,
            "post_run_active": post_run_active,
            "post_run_remaining_sec": round(post_run_remaining, 1),
        })
        return status
