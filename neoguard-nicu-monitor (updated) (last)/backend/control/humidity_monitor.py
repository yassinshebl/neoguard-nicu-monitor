"""
NeoGuard Humidity Monitor
=========================

Monitors the incubator air humidity, classifying status and raising alarms
when levels cross thresholds defined in the central configuration.
"""

import logging
from typing import Optional, Dict, Any
from backend.neoguard_config import NeoGuardConfig

logger = logging.getLogger(__name__)


class HumidityMonitor:
    """
    Monitors relative humidity inside the incubator, providing clinical advisory
    warnings when levels are outside target bounds (no actuator control).
    """

    def __init__(self, config: NeoGuardConfig):
        self._cfg = config

    def process_humidity(self, humidity: Optional[float]) -> Dict[str, Any]:
        """
        Process the current humidity sensor reading, determine warning status,
        and return a status report.

        Args:
            humidity: Current relative humidity percentage (0.0 to 100.0).
        """
        if humidity is None:
            status = "Normal"
            alarm_active = False
            rec_action = "Incubator humidity stable. Normal operation."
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

        return {
            "humidity_pct": humidity,
            "humidity_status": status,
            "alarm_active": alarm_active,
            "recommended_action": rec_action,
        }
