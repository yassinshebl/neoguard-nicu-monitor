"""
NeoGuard Arduino Vibration Motor Serial Client
===============================================

Communicates with an Arduino Uno over USB serial to control
DRV2605L haptic vibration motors via a TCA9548A I²C multiplexer.

Serial Protocol (newline-terminated ASCII commands):
  Pi → Arduino:
    SVS_START    — Start stochastic vibratory stimulation (4 motors, randomized)
    SVS_STOP     — Stop SVS
    RESCUE_START — Start rescue vibration (1 motor, constant high-freq)
    RESCUE_STOP  — Stop rescue vibration
    STOP_ALL     — Emergency stop all motors
    PING         — Connectivity check
    STATUS       — Query current motor states

  Arduino → Pi:
    OK:<cmd>        — Command acknowledged
    ERR:<message>   — Error response
    STATUS:<json>   — Status response

When ARDUINO_SERIAL_ENABLED=False (default), all commands are logged
but not transmitted over serial.
"""

import logging
import threading
from typing import Optional

logger = logging.getLogger(__name__)


class ArduinoVibrationClient:
    """
    Serial client for the Arduino vibration controller.

    Thread-safe: all serial operations are protected by a lock.
    Supports simulation mode (log-only) when serial is disabled.
    """

    def __init__(self, config):
        self._cfg = config
        self._serial = None
        self._lock = threading.Lock()
        self._connected = False

        if config.ARDUINO_SERIAL_ENABLED and not config.SIMULATION_MODE:
            self._connect()
        else:
            logger.info(
                "[ARDUINO-CLIENT] Serial DISABLED (simulation mode or "
                "ARDUINO_SERIAL_ENABLED=False). Commands will be logged only."
            )

    def _connect(self) -> None:
        """Establish serial connection to the Arduino."""
        try:
            import serial
            self._serial = serial.Serial(
                port=self._cfg.ARDUINO_SERIAL_PORT,
                baudrate=self._cfg.ARDUINO_BAUD_RATE,
                timeout=2.0,
            )
            self._connected = True
            logger.info(
                f"[ARDUINO-CLIENT] Connected to {self._cfg.ARDUINO_SERIAL_PORT} "
                f"@ {self._cfg.ARDUINO_BAUD_RATE} baud"
            )
        except ImportError:
            logger.error("[ARDUINO-CLIENT] pyserial not installed. pip install pyserial")
            self._connected = False
        except Exception as e:
            logger.error(f"[ARDUINO-CLIENT] Serial connection failed: {e}")
            self._connected = False

    def send_cmd(self, cmd: str) -> str:
        """
        Send a command string to the Arduino and read the response.

        Args:
            cmd: Command string (e.g. 'SVS_START')

        Returns:
            Response string from Arduino, or 'SIM:OK:<cmd>' in simulation mode.
        """
        with self._lock:
            if not self._connected or self._serial is None:
                logger.info(f"[ARDUINO-CLIENT] [SIM] → {cmd}")
                return f"SIM:OK:{cmd}"

            try:
                self._serial.write(f"{cmd}\n".encode("ascii"))
                self._serial.flush()
                response = self._serial.readline().decode("ascii").strip()
                logger.info(f"[ARDUINO-CLIENT] → {cmd} | ← {response}")
                return response
            except Exception as e:
                logger.error(f"[ARDUINO-CLIENT] Serial error on '{cmd}': {e}")
                return f"ERR:{e}"

    # ------------------------------------------------------------------
    # High-Level Commands
    # ------------------------------------------------------------------

    def ping(self) -> str:
        """Test connectivity."""
        return self.send_cmd("PING")

    def svs_start(self) -> str:
        """Start stochastic vibratory stimulation (SVS) on channels 0–3."""
        return self.send_cmd("SVS_START")

    def svs_stop(self) -> str:
        """Stop SVS vibration."""
        return self.send_cmd("SVS_STOP")

    def rescue_start(self) -> str:
        """Start rescue vibration on channel 4 (high-frequency constant)."""
        return self.send_cmd("RESCUE_START")

    def rescue_stop(self) -> str:
        """Stop rescue vibration."""
        return self.send_cmd("RESCUE_STOP")

    def stop_all(self) -> str:
        """Emergency stop: turn off all motors immediately."""
        return self.send_cmd("STOP_ALL")

    def get_status(self) -> str:
        """Query current motor status from the Arduino."""
        return self.send_cmd("STATUS")

    # ------------------------------------------------------------------
    # State Queries
    # ------------------------------------------------------------------

    @property
    def is_connected(self) -> bool:
        return self._connected

    def shutdown(self) -> None:
        """Safe shutdown: stop all motors and close serial port."""
        logger.info("[ARDUINO-CLIENT] Shutdown requested")
        try:
            self.stop_all()
        except Exception as e:
            logger.error(f"[ARDUINO-CLIENT] Error during stop_all: {e}")

        with self._lock:
            if self._serial is not None:
                try:
                    self._serial.close()
                except Exception:
                    pass
                self._serial = None
                self._connected = False
        logger.info("[ARDUINO-CLIENT] Shutdown complete")
