"""
NeoGuard Actuator Hardware Abstraction Layer
=============================================

Provides a clean interface for controlling physical actuators
(vibrators, heater, fan, buzzer) without scattering GPIO logic
across the project.

Two concrete implementations:
  - SimulationActuatorDriver : logs changes, no hardware access
  - RaspberryPiGPIOActuatorDriver : real GPIO pins (RPi only)

Use the factory function create_actuator_driver() to get the
correct driver based on the current configuration.
"""

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------
# Actuator State Snapshot
# ------------------------------------------------------------------
@dataclass
class ActuatorState:
    """Immutable snapshot of all actuator states."""
    vibrators: bool = False
    heater: bool = False
    fan: bool = False
    buzzer: bool = False
    humidifier: bool = False
    svs_active: bool = False
    rescue_active: bool = False
    # Confirmed-apnea termination burst (TerminationActuatorController),
    # distinct from svs_active. See pi_services/termination/.
    termination_active: bool = False
    last_change_time: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "vibrators": self.vibrators,
            "heater": self.heater,
            "fan": self.fan,
            "buzzer": self.buzzer,
            "humidifier": self.humidifier,
            "svs_active": self.svs_active,
            "rescue_active": self.rescue_active,
            "termination_active": self.termination_active,
            "last_change_time": self.last_change_time,
        }


# ------------------------------------------------------------------
# Abstract Base Driver
# ------------------------------------------------------------------
class ActuatorDriver(ABC):
    """
    Abstract interface for actuator control.

    All concrete drivers must implement these methods.
    Business logic modules call these methods without knowing
    whether the system is running in simulation or on real hardware.
    """

    @abstractmethod
    def set_vibrators(self, enabled: bool) -> None:
        """Enable or disable mattress vibration motors."""
        ...

    @abstractmethod
    def set_heater(self, enabled: bool) -> None:
        """Enable or disable the heating element."""
        ...

    @abstractmethod
    def set_fan(self, enabled: bool) -> None:
        """Enable or disable the circulation fan."""
        ...

    @abstractmethod
    def set_buzzer(self, enabled: bool) -> None:
        """Enable or disable the alarm buzzer."""
        ...

    @abstractmethod
    def set_humidifier(self, enabled: bool) -> None:
        """Enable or disable the humidifier relay."""
        ...

    @abstractmethod
    def all_off(self) -> None:
        """Turn ALL actuators OFF immediately. Used for safe shutdown."""
        ...

    @abstractmethod
    def get_state(self) -> ActuatorState:
        """Return the current state of all actuators."""
        ...

    @abstractmethod
    def shutdown(self) -> None:
        """Perform safe shutdown. Must turn all actuators OFF."""
        ...


# ------------------------------------------------------------------
# Simulation Driver
# ------------------------------------------------------------------
class SimulationActuatorDriver(ActuatorDriver):
    """
    Simulation driver that logs actuator changes without touching hardware.

    Safe for development, testing, and CI environments.
    Every state change is logged with a timestamp for debugging and
    automated test verification.
    """

    def __init__(self):
        self._vibrators = False
        self._heater = False
        self._fan = False
        self._buzzer = False
        self._humidifier = False
        self._last_change_time: Optional[str] = None
        self._change_log: list[dict] = []

        # Safe startup state: everything OFF
        logger.info("[SIM-ACTUATOR] SimulationActuatorDriver initialised — all actuators OFF")

    def _record_change(self, actuator: str, enabled: bool) -> None:
        """Record every state transition with timestamp."""
        ts = datetime.now(timezone.utc).isoformat()
        self._last_change_time = ts
        entry = {
            "timestamp": ts,
            "actuator": actuator,
            "state": "ON" if enabled else "OFF",
        }
        self._change_log.append(entry)
        action = "ON" if enabled else "OFF"
        logger.info(f"[SIM-ACTUATOR] {actuator} → {action} at {ts}")

    def set_vibrators(self, enabled: bool) -> None:
        if enabled != self._vibrators:
            self._vibrators = enabled
            self._record_change("vibrators", enabled)

    def set_heater(self, enabled: bool) -> None:
        if enabled != self._heater:
            self._heater = enabled
            self._record_change("heater", enabled)

    def set_fan(self, enabled: bool) -> None:
        if enabled != self._fan:
            self._fan = enabled
            self._record_change("fan", enabled)

    def set_buzzer(self, enabled: bool) -> None:
        if enabled != self._buzzer:
            self._buzzer = enabled
            self._record_change("buzzer", enabled)

    def set_humidifier(self, enabled: bool) -> None:
        if enabled != self._humidifier:
            self._humidifier = enabled
            self._record_change("humidifier", enabled)

    def all_off(self) -> None:
        self.set_vibrators(False)
        self.set_heater(False)
        self.set_fan(False)
        self.set_buzzer(False)
        self.set_humidifier(False)

    def get_state(self) -> ActuatorState:
        return ActuatorState(
            vibrators=self._vibrators,
            heater=self._heater,
            fan=self._fan,
            buzzer=self._buzzer,
            humidifier=self._humidifier,
            last_change_time=self._last_change_time,
        )

    def get_change_log(self) -> list[dict]:
        """Return the full history of state changes (for testing)."""
        return list(self._change_log)

    def shutdown(self) -> None:
        """Safe shutdown: turn everything OFF."""
        logger.info("[SIM-ACTUATOR] Shutdown requested — turning all actuators OFF")
        self.all_off()
        logger.info("[SIM-ACTUATOR] Shutdown complete")


# ------------------------------------------------------------------
# Raspberry Pi GPIO Driver
# ------------------------------------------------------------------
class RaspberryPiGPIOActuatorDriver(ActuatorDriver):
    """
    Real GPIO driver for Raspberry Pi.

    DISABLED BY DEFAULT. Only activated when:
      - SIMULATION_MODE = False
      - GPIO_ENABLED = True
      - Running on a Raspberry Pi with RPi.GPIO available

    Safety guarantees:
      - All actuators are OFF during initialisation
      - All actuators are OFF during shutdown
      - Exceptions are caught and actuators turned OFF
      - GPIO cleanup is performed on shutdown

    NOTE: This driver controls relays/transistors via GPIO pins.
    An independent physical thermal cutoff, fuse, and thermostat
    should ALWAYS be installed outside of software control for
    safety-critical actuators like heaters.
    """

    def __init__(self, config):
        """
        Initialise GPIO pins.

        Args:
            config: NeoGuardConfig instance with pin assignments.
        """
        self._config = config
        self._vibrators = False
        self._heater = False
        self._fan = False
        self._buzzer = False
        self._humidifier = False
        self._last_change_time: Optional[str] = None
        self._gpio = None

        try:
            import RPi.GPIO as GPIO
            self._gpio = GPIO
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)

            # Setup all pins as output
            # NOTE: Vibration is controlled via I2S/ALSA audio, NEVER GPIO:
            #   - SVS prevention:        AudioSVSController -> MAX98357A -> LRA
            #   - Confirmed-apnea burst: TerminationActuatorController ->
            #                            MAX98357A -> VLV101040A LRA
            # Only heater, fan, humidifier, and buzzer use GPIO.
            pins = [
                config.GPIO_PIN_HEATER,
                config.GPIO_PIN_FAN,
                config.GPIO_PIN_HUMIDIFIER,
                config.GPIO_PIN_BUZZER,
            ]
            for pin in pins:
                GPIO.setup(pin, GPIO.OUT, initial=GPIO.LOW)

            logger.info(
                f"[GPIO-ACTUATOR] Initialised GPIO pins: "
                f"HEAT={config.GPIO_PIN_HEATER}, "
                f"FAN={config.GPIO_PIN_FAN}, "
                f"HUM={config.GPIO_PIN_HUMIDIFIER}, "
                f"BUZZ={config.GPIO_PIN_BUZZER} "
                f"— all OFF"
            )

        except ImportError:
            logger.error(
                "[GPIO-ACTUATOR] RPi.GPIO not available! "
                "Cannot control hardware. Falling back to safe OFF state."
            )
            raise RuntimeError("RPi.GPIO is not installed. Cannot use GPIO driver.")

        except Exception as e:
            logger.error(f"[GPIO-ACTUATOR] GPIO initialisation failed: {e}")
            self._safe_cleanup()
            raise

    def _set_pin(self, pin: int, high: bool) -> None:
        """Set a GPIO pin HIGH or LOW with error handling."""
        if self._gpio is None:
            return
        try:
            self._gpio.output(pin, self._gpio.HIGH if high else self._gpio.LOW)
        except Exception as e:
            logger.error(f"[GPIO-ACTUATOR] Failed to set pin {pin}: {e}")
            self._safe_cleanup()

    def _record_change(self, actuator: str, enabled: bool) -> None:
        ts = datetime.now(timezone.utc).isoformat()
        self._last_change_time = ts
        action = "ON" if enabled else "OFF"
        logger.info(f"[GPIO-ACTUATOR] {actuator} → {action} at {ts}")

    def set_vibrators(self, enabled: bool) -> None:
        if enabled != self._vibrators:
            self._vibrators = enabled
            # Vibration (SVS prevention or termination burst) is controlled
            # via I2S/ALSA audio (AudioSVSController / TerminationActuatorController),
            # never GPIO. This flag only tracks state for ActuatorState reporting.
            self._record_change("vibrators", enabled)

    def set_heater(self, enabled: bool) -> None:
        if enabled != self._heater:
            self._heater = enabled
            self._set_pin(self._config.GPIO_PIN_HEATER, enabled)
            self._record_change("heater", enabled)

    def set_fan(self, enabled: bool) -> None:
        if enabled != self._fan:
            self._fan = enabled
            self._set_pin(self._config.GPIO_PIN_FAN, enabled)
            self._record_change("fan", enabled)

    def set_buzzer(self, enabled: bool) -> None:
        if enabled != self._buzzer:
            self._buzzer = enabled
            self._set_pin(self._config.GPIO_PIN_BUZZER, enabled)
            self._record_change("buzzer", enabled)

    def set_humidifier(self, enabled: bool) -> None:
        if enabled != self._humidifier:
            self._humidifier = enabled
            self._set_pin(self._config.GPIO_PIN_HUMIDIFIER, enabled)
            self._record_change("humidifier", enabled)

    def all_off(self) -> None:
        self.set_vibrators(False)
        self.set_heater(False)
        self.set_fan(False)
        self.set_buzzer(False)
        self.set_humidifier(False)

    def get_state(self) -> ActuatorState:
        return ActuatorState(
            vibrators=self._vibrators,
            heater=self._heater,
            fan=self._fan,
            buzzer=self._buzzer,
            humidifier=self._humidifier,
            last_change_time=self._last_change_time,
        )

    def _safe_cleanup(self) -> None:
        """Best-effort GPIO cleanup."""
        try:
            if self._gpio is not None:
                self._gpio.cleanup()
        except Exception:
            pass

    def shutdown(self) -> None:
        """Safe shutdown: turn all OFF and cleanup GPIO."""
        logger.info("[GPIO-ACTUATOR] Shutdown requested — turning all actuators OFF")
        try:
            self.all_off()
        except Exception as e:
            logger.error(f"[GPIO-ACTUATOR] Error during shutdown all_off: {e}")
        finally:
            self._safe_cleanup()
            logger.info("[GPIO-ACTUATOR] Shutdown complete, GPIO cleaned up")


# ------------------------------------------------------------------
# Factory Function
# ------------------------------------------------------------------
def create_actuator_driver(config=None) -> ActuatorDriver:
    """
    Factory method to create the appropriate actuator driver
    based on the current configuration.

    Args:
        config: Optional NeoGuardConfig instance. If None, uses the
                module-level singleton from neoguard_config.

    Returns:
        An ActuatorDriver instance (Simulation or GPIO).
    """
    if config is None:
        from backend.neoguard_config import cfg
        config = cfg

    if config.SIMULATION_MODE:
        logger.info("[ACTUATOR-FACTORY] SIMULATION_MODE=True → SimulationActuatorDriver")
        return SimulationActuatorDriver()

    if not config.GPIO_ENABLED:
        logger.warning(
            "[ACTUATOR-FACTORY] SIMULATION_MODE=False but GPIO_ENABLED=False. "
            "Using SimulationActuatorDriver for safety."
        )
        return SimulationActuatorDriver()

    logger.info("[ACTUATOR-FACTORY] Creating RaspberryPiGPIOActuatorDriver")
    return RaspberryPiGPIOActuatorDriver(config)
