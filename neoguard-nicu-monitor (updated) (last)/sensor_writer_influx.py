#!/usr/bin/env python3
"""
SHT31 + MAX30102 -> InfluxDB writer
═══════════════════════════════════
For Raspberry Pi using alternate software I2C bus 3 (pins 16/18) or default I2C bus 1.

Writes three InfluxDB measurements:
1) physiological_vitals
2) incubator_environment
3) system_status

Optionally forwards PPG readings to NeoGuard FastAPI backend's live apnea detection API.
"""

import argparse
import logging
import os
import signal
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

try:
    import requests
except ImportError:
    requests = None

try:
    from dotenv import load_dotenv
    from pathlib import Path
    env_path = Path(__file__).resolve().parent / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=True)
    else:
        load_dotenv(override=True)
except ImportError:
    pass


logger = logging.getLogger("sensor_writer_influx")


# ═══════════════════════════════════════════════════════════════
#  Sensor Reader — MAX30102 + SHT31 on I2C
# ═══════════════════════════════════════════════════════════════

class SensorReader:
    """
    Reads MAX30102 and SHT31 continuously in a background thread.
    MAX30102 is sampled at ~100 Hz for simple beat detection.
    SHT31 is read once per second.
    """

    MAX30102_ADDRESS = 0x57
    SHT31_ADDRESSES = (0x44, 0x45)

    def __init__(self, bus_num: int = 3):
        self.bus_num = bus_num
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        self._max_sensor = None
        self._i2c_driver = None
        self._sht_bus = None
        self._sht31_addr: Optional[int] = None

        self._max_ok = False
        self._sht_ok = False

        self._ir_buffer = deque(maxlen=100)
        self._red_buffer = deque(maxlen=100)
        self._beat_times = deque(maxlen=8)
        self._last_ir = 0
        self._was_rising = False

        self._latest = {
            "timestamp": None,
            "heart_rate": None,
            "spo2": None,
            "temperature_c": None,
            "skin_temp_c": None,
            "humidity_pct": None,
            "ir_raw": 0,
            "red_raw": 0,
            "max30102_ok": False,
            "sht31_ok": False,
            "sensor_ok": False,
        }

    def init_sensors(self) -> bool:
        """Initialize both sensors. Returns True if at least one sensor is available."""
        self._init_max30102()
        self._init_sht31()

        any_sensor_ok = self._max_ok or self._sht_ok
        if not any_sensor_ok:
            logger.error("No sensors detected on I2C bus %s", self.bus_num)
        return any_sensor_ok

    def _init_max30102(self) -> None:
        try:
            import qwiic_i2c
            import qwiic_max3010x
        except ImportError as exc:
            logger.error("Missing MAX30102 library: %s", exc)
            return

        try:
            try:
                self._i2c_driver = qwiic_i2c.get_i2c_driver(iBus=self.bus_num)
            except AttributeError:
                self._i2c_driver = qwiic_i2c.getI2CDriver(iBus=self.bus_num)

            self._max_sensor = qwiic_max3010x.QwiicMax3010x(
                address=self.MAX30102_ADDRESS,
                i2c_driver=self._i2c_driver,
            )

            if not self._max_sensor.begin():
                logger.error("MAX30102 not detected at 0x57 on I2C bus %s", self.bus_num)
                return

            self._max_sensor.setup(
                powerLevel=0x1F,     # LED brightness
                sampleAverage=4,
                ledMode=2,           # Red + IR
                sampleRate=100,
                pulseWidth=411,
                adcRange=4096,
            )
            self._max_ok = True
            logger.info("MAX30102 initialized at 0x57 on I2C bus %s", self.bus_num)

        except Exception as exc:
            logger.error("MAX30102 init failed: %s", exc)

    def _init_sht31(self) -> None:
        try:
            from smbus2 import SMBus
        except ImportError as exc:
            logger.error("Missing SHT31 library: %s", exc)
            return

        try:
            self._sht_bus = SMBus(self.bus_num)
            self._sht31_addr = self._find_sht31()
            if self._sht31_addr is None:
                logger.error("SHT31 not detected at 0x44/0x45 on I2C bus %s", self.bus_num)
                return

            self._sht_ok = True
            logger.info("SHT31 initialized at %s on I2C bus %s", hex(self._sht31_addr), self.bus_num)

        except Exception as exc:
            logger.error("SHT31 init failed: %s", exc)
            self._sht_bus = None

    def _find_sht31(self) -> Optional[int]:
        from smbus2 import i2c_msg

        if self._sht_bus is None:
            return None

        for addr in self.SHT31_ADDRESSES:
            try:
                # Soft reset command.
                write = i2c_msg.write(addr, [0x30, 0xA2])
                self._sht_bus.i2c_rdwr(write)
                time.sleep(0.05)
                return addr
            except Exception:
                continue
        return None

    @staticmethod
    def _sht31_crc8(data: List[int]) -> int:
        """CRC-8 for SHT31: polynomial 0x31, init 0xFF."""
        crc = 0xFF
        for byte in data:
            crc ^= byte
            for _ in range(8):
                if crc & 0x80:
                    crc = ((crc << 1) ^ 0x31) & 0xFF
                else:
                    crc = (crc << 1) & 0xFF
        return crc

    def _read_sht31(self) -> Tuple[Optional[float], Optional[float], Optional[str]]:
        if self._sht_bus is None or self._sht31_addr is None:
            return None, None, "SHT31 not available"

        from smbus2 import i2c_msg

        try:
            # High repeatability, clock stretching disabled.
            write = i2c_msg.write(self._sht31_addr, [0x24, 0x00])
            self._sht_bus.i2c_rdwr(write)
            time.sleep(0.02)

            read = i2c_msg.read(self._sht31_addr, 6)
            self._sht_bus.i2c_rdwr(read)
            data = list(read)

            if self._sht31_crc8(data[0:2]) != data[2]:
                return None, None, "temperature CRC error"
            if self._sht31_crc8(data[3:5]) != data[5]:
                return None, None, "humidity CRC error"

            raw_temp = (data[0] << 8) | data[1]
            raw_hum = (data[3] << 8) | data[4]

            temperature_c = -45.0 + (175.0 * raw_temp / 65535.0)
            humidity_pct = 100.0 * raw_hum / 65535.0
            return temperature_c, humidity_pct, None

        except Exception as exc:
            return None, None, str(exc)

    @staticmethod
    def _calculate_hr(beat_times: deque) -> Optional[float]:
        if len(beat_times) < 2:
            return None

        intervals = [
            beat_times[i] - beat_times[i - 1]
            for i in range(1, len(beat_times))
        ]
        avg_interval = sum(intervals) / len(intervals)
        if avg_interval <= 0:
            return None

        bpm = 60.0 / avg_interval
        if bpm < 40 or bpm > 220:
            return None
        return bpm

    @staticmethod
    def _calculate_spo2(red_values: List[int], ir_values: List[int]) -> Optional[float]:
        if len(red_values) < 50 or len(ir_values) < 50:
            return None

        red_dc = sum(red_values) / len(red_values)
        ir_dc = sum(ir_values) / len(ir_values)
        red_ac = max(red_values) - min(red_values)
        ir_ac = max(ir_values) - min(ir_values)

        if red_dc == 0 or ir_dc == 0 or ir_ac == 0:
            return None

        ratio = (red_ac / red_dc) / (ir_ac / ir_dc)
        spo2 = 110.0 - 25.0 * ratio
        return max(70.0, min(100.0, spo2))

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        logger.info("Sensor reader thread started")

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

        if self._sht_bus is not None:
            try:
                self._sht_bus.close()
            except Exception:
                pass
            self._sht_bus = None

        logger.info("Sensor reader stopped")

    def _run_loop(self) -> None:
        last_calc_time = 0.0

        while self._running:
            now = time.time()
            ir = 0
            red = 0

            try:
                # MAX30102: fast sampling for beat detection.
                if self._max_ok and self._max_sensor is not None:
                    ir = int(self._max_sensor.getIR())
                    red = int(self._max_sensor.getRed())

                    if ir > 1000 and red > 1000:
                        self._ir_buffer.append(ir)
                        self._red_buffer.append(red)

                        if len(self._ir_buffer) > 20:
                            avg_ir = sum(self._ir_buffer) / len(self._ir_buffer)

                            if ir > avg_ir and ir > self._last_ir:
                                self._was_rising = True

                            if self._was_rising and ir < self._last_ir and ir > avg_ir:
                                if len(self._beat_times) == 0 or now - self._beat_times[-1] > 0.35:
                                    self._beat_times.append(now)
                                self._was_rising = False

                        self._last_ir = ir
                    else:
                        # No finger/contact on the sensor (low IR/RED). Clear all
                        # buffered signal state immediately so a stale beat
                        # history can't keep producing an HR/SpO2 value after
                        # contact is lost — without this, the buffers (maxlen
                        # deques) simply stop receiving new samples and freeze,
                        # making old readings look live indefinitely.
                        self._ir_buffer.clear()
                        self._red_buffer.clear()
                        self._beat_times.clear()
                        self._was_rising = False
                        self._last_ir = 0

                # Calculate and update latest values once per second.
                if now - last_calc_time >= 1.0:
                    hr = self._calculate_hr(self._beat_times) if self._max_ok else None
                    spo2 = self._calculate_spo2(list(self._red_buffer), list(self._ir_buffer)) if self._max_ok else None

                    temp_c = None
                    humidity = None
                    if self._sht_ok:
                        temp_c, humidity, sht_err = self._read_sht31()
                        if sht_err:
                            logger.debug("SHT31 read warning: %s", sht_err)

                    # Read MAX30102 internal die temperature as baby skin temperature proxy.
                    # No fabricated fallback: if the read fails or is invalid,
                    # skin_temp stays None rather than inventing a "realistic"
                    # value (real hardware mode must never show a fake reading).
                    skin_temp = None
                    if self._max_ok and self._max_sensor is not None:
                        try:
                            skin_temp = self._max_sensor.readTemperature()
                        except Exception as e:
                            logger.debug("MAX30102 temperature read failed: %s", e)
                            skin_temp = None
                        if skin_temp is not None and skin_temp <= 0:
                            skin_temp = None

                    # SHT31 status reflects whether THIS cycle's read actually
                    # succeeded, not just whether the sensor was detected at
                    # startup — a disconnect/CRC failure must show as offline.
                    sht_ok_now = self._sht_ok and temp_c is not None and humidity is not None

                    with self._lock:
                        self._latest.update({
                            "timestamp": datetime.now(timezone.utc),
                            "heart_rate": round(hr, 1) if hr is not None else None,
                            "spo2": round(spo2, 1) if spo2 is not None else None,
                            "temperature_c": round(temp_c, 2) if temp_c is not None else None,
                            "skin_temp_c": round(skin_temp, 2) if skin_temp is not None else None,
                            "humidity_pct": round(humidity, 2) if humidity is not None else None,
                            "ir_raw": ir,
                            "red_raw": red,
                            "max30102_ok": self._max_ok,
                            "sht31_ok": sht_ok_now,
                            "sensor_ok": self._max_ok or self._sht_ok,
                        })

                    last_calc_time = now

                time.sleep(0.01)

            except Exception as exc:
                logger.error("Sensor read error: %s", exc)
                with self._lock:
                    self._latest["sensor_ok"] = False
                time.sleep(0.5)

    def get_latest_reading(self) -> Dict:
        with self._lock:
            return self._latest.copy()


# ═══════════════════════════════════════════════════════════════
#  InfluxDB Writer
# ═══════════════════════════════════════════════════════════════

class InfluxWriter:
    def __init__(
        self,
        url: str,
        token: str,
        org: str,
        bucket: str,
        patient_id: str,
        incubator_id: str,
        insecure: bool = False,
    ):
        try:
            from influxdb_client import InfluxDBClient, Point
            from influxdb_client.client.write_api import SYNCHRONOUS
        except ImportError as exc:
            raise RuntimeError("Missing library. Install: pip install influxdb-client") from exc

        self.Point = Point
        self.url = url
        self.org = org
        self.bucket = bucket
        self.patient_id = patient_id
        self.incubator_id = incubator_id
        self._database_status = "connected"

        self.client = InfluxDBClient(
            url=url,
            token=token,
            org=org,
            verify_ssl=not insecure,
            timeout=10000,
        )
        self.write_api = self.client.write_api(write_options=SYNCHRONOUS)

    def health_check(self) -> bool:
        try:
            health = self.client.health()
            logger.info("InfluxDB health: %s", health.status)
            self._database_status = "connected" if str(health.status).lower() == "pass" else "write_failed"
            return self._database_status == "connected"
        except Exception as exc:
            logger.warning("InfluxDB health check failed: %s", exc)
            self._database_status = "write_failed"
            return False

    @staticmethod
    def _status(ok: bool) -> str:
        return "online" if ok else "offline"

    def build_points(self, reading: Dict) -> List:
        """Build InfluxDB points. Skip None/missing fields entirely."""
        now = reading.get("timestamp") or datetime.now(timezone.utc)
        points = []

        hr = reading.get("heart_rate")
        spo2 = reading.get("spo2")
        temp_c = reading.get("temperature_c")
        skin_temp_c = reading.get("skin_temp_c")
        humidity = reading.get("humidity_pct")
        ir_raw = reading.get("ir_raw")
        red_raw = reading.get("red_raw")

        max_ok = bool(reading.get("max30102_ok"))
        sht_ok = bool(reading.get("sht31_ok"))

        # 1) physiological_vitals
        vitals = (
            self.Point("physiological_vitals")
            .tag("patient_id", self.patient_id)
            .tag("incubator_id", self.incubator_id)
            .tag("source", f"raspberry_pi_i2c_bus_{reading.get('bus_num', 3)}")
            .time(now)
        )

        # Raw IR/RED alone must NOT create a "valid" physiological_vitals row
        # — they're debug/diagnostic fields, not a real reading. Only attach
        # them once at least one real vital (HR/SpO2/skin temp) is present.
        has_vitals_field = False
        if hr is not None:
            vitals = vitals.field("heart_rate", float(int(round(float(hr)))))
            has_vitals_field = True
        if spo2 is not None:
            vitals = vitals.field("spo2", float(int(round(float(spo2)))))
            has_vitals_field = True
        if skin_temp_c is not None:
            vitals = vitals.field("skin_temp", float(skin_temp_c))
            has_vitals_field = True

        if has_vitals_field:
            if ir_raw is not None:
                vitals = vitals.field("ir_raw", int(ir_raw))
            if red_raw is not None:
                vitals = vitals.field("red_raw", int(red_raw))
            points.append(vitals)

        # 2) incubator_environment
        env = (
            self.Point("incubator_environment")
            .tag("incubator_id", self.incubator_id)
            .tag("source", f"sht31_i2c_bus_{reading.get('bus_num', 3)}")
            .time(now)
        )

        has_env_field = False
        if temp_c is not None:
            env = env.field("air_temp", float(temp_c))
            has_env_field = True
        if humidity is not None:
            env = env.field("humidity", float(humidity))
            has_env_field = True

        if has_env_field:
            points.append(env)

        # 3) system_status
        status = (
            self.Point("system_status")
            .tag("incubator_id", self.incubator_id)
            .field("ppg_status", self._status(max_ok))
            .field("temperature_sensor_status", self._status(sht_ok))
            .field("database_status", self._database_status)
            .field("hardware_mode", "real_hardware")
            .time(now)
        )
        points.append(status)

        return points

    def write_reading(self, reading: Dict) -> int:
        points = self.build_points(reading)
        if not points:
            return 0
        try:
            self.write_api.write(bucket=self.bucket, org=self.org, record=points)
            self._database_status = "connected"
            return len(points)
        except Exception as exc:
            self._database_status = "write_failed"
            logger.error("Influx write failed: %s", exc)
            raise

    def close(self) -> None:
        try:
            self.client.close()
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════
#  Live Apnea Detection API Forwarding
# ═══════════════════════════════════════════════════════════════

def post_live_apnea_detection(
    reading: Dict,
    patient_id: str,
    backend_url: str,
    timeout: float = 2.0,
    enable_forwarding: bool = False,
) -> None:
    if not enable_forwarding:
        return
    if requests is None:
        logger.warning("Optional requests package is missing, API forwarding disabled.")
        return

    hr = reading.get("heart_rate")
    spo2 = reading.get("spo2")

    # If both HR and SpO2 are missing and there is no respiration data, skip the API call
    if hr is None and spo2 is None:
        logger.info("Insufficient live detection input. Skipping API call.")
        return

    payload = {
        "time_since_last_breath_sec": None,
        "max_pause_sec": None,
        "mean_rr": None,
        "min_rr": None,
        "max_rr": None,
        "heart_rate": int(round(float(hr))) if hr is not None else None,
        "spo2": int(round(float(spo2))) if spo2 is not None else None,
        "signal_quality": "ppg_only_no_respiration",
        "store_result": True,
    }

    try:
        url = f"{backend_url}/api/patients/{patient_id}/apnea-detection/live"
        response = requests.post(url, json=payload, timeout=timeout)
        if response.status_code == 200:
            data = response.json()
            det_class = data.get("detection_class", "unknown")
            if det_class != "no_apnea":
                logger.warning("Apnea warning: %s", det_class)
        else:
            logger.warning("Backend Live API responded with code %s", response.status_code)
    except Exception as exc:
        logger.warning("Backend API live call failed: %s", exc)


# ═══════════════════════════════════════════════════════════════
#  CLI + Main Loop
# ═══════════════════════════════════════════════════════════════

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Write SHT31 temperature/humidity + MAX30102 HR/SpO2 to InfluxDB",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("--patient-id", default=os.getenv("PATIENT_ID", "baby_001"), help="Patient ID tag")
    parser.add_argument("--incubator-id", default=os.getenv("INCUBATOR_ID", "incubator_01"), help="Incubator ID tag")
    parser.add_argument("--i2c-bus", type=int, default=int(os.getenv("I2C_BUS", "3")), help="I2C bus number; bus 3 = pins 16/18")
    parser.add_argument("--write-interval", type=float, default=float(os.getenv("WRITE_INTERVAL", "1.0")), help="Influx write interval in seconds")

    parser.add_argument("--influx-url", default=os.getenv("INFLUX_URL", "https://influxdb.galalabot.app"))
    parser.add_argument("--influx-org", default=os.getenv("INFLUX_ORG", "NeoGuard"))
    parser.add_argument("--influx-bucket", default=os.getenv("INFLUX_BUCKET", "sensor_data"))
    parser.add_argument("--influx-token", default=os.getenv("INFLUX_TOKEN"), help="Influx token or INFLUX_TOKEN env var")
    parser.add_argument("--backend-url", default=os.getenv("BACKEND_URL") or os.getenv("NEOGUARD_API_URL") or "https://neoguard.galalabot.app", help="NeoGuard Backend URL")
    parser.add_argument("--enable-apnea-detection-call", action="store_true", default=(os.getenv("ENABLE_APNEA_DETECTION_CALL", "false").lower() == "true"), help="Enable live forwarding")
    parser.add_argument("--api-timeout", type=float, default=float(os.getenv("API_TIMEOUT", "2.0")), help="Timeout for live API call")

    parser.add_argument("--insecure", action="store_true", help="Disable HTTPS certificate verification")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")

    return parser


def format_reading(reading: Dict, wrote_points: Optional[int] = None) -> str:
    hr = reading.get("heart_rate")
    spo2 = reading.get("spo2")
    temp = reading.get("temperature_c")
    skin_temp = reading.get("skin_temp_c")
    hum = reading.get("humidity_pct")
    ir = reading.get("ir_raw", 0)
    red = reading.get("red_raw", 0)

    hr_text = f"{hr:.1f} bpm" if hr is not None else "--"
    spo2_text = f"{spo2:.1f}%" if spo2 is not None else "--"
    temp_text = f"{temp:.2f} °C" if temp is not None else "--"
    skin_temp_text = f"{skin_temp:.2f} °C" if skin_temp is not None else "--"
    hum_text = f"{hum:.2f}%" if hum is not None else "--"

    parts = [
        f"HR={hr_text}",
        f"SpO2={spo2_text}",
        f"AirTemp={temp_text}",
        f"SkinTemp={skin_temp_text}",
        f"Humidity={hum_text}",
        f"IR={ir}",
        f"RED={red}",
        f"MAX30102={'OK' if reading.get('max30102_ok') else 'OFFLINE'}",
        f"SHT31={'OK' if reading.get('sht31_ok') else 'OFFLINE'}",
    ]
    if wrote_points is not None:
        parts.append(f"Influx points written={wrote_points}")
    return " | ".join(parts)


def main() -> int:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    if not args.influx_token:
        print("[ERROR] Missing Influx token. Set it with:")
        print("  export INFLUX_TOKEN='PASTE_YOUR_TOKEN_HERE'")
        print("or pass:")
        print("  --influx-token 'PASTE_YOUR_TOKEN_HERE'")
        return 2

    stop_event = threading.Event()

    def handle_stop(signum, frame):  # noqa: ARG001
        stop_event.set()

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    print("\n" + "═" * 72)
    print("  SHT31 + MAX30102 -> InfluxDB and Live API")
    print("═" * 72)
    print(f"  I2C bus:       {args.i2c_bus}  (physical pins 16 SDA / 18 SCL if configured)")
    print(f"  Influx URL:    {args.influx_url}")
    print(f"  Org/Bucket:    {args.influx_org} / {args.influx_bucket}")
    print(f"  Patient ID:    {args.patient_id}")
    print(f"  Incubator ID:  {args.incubator_id}")
    print(f"  Backend URL:   {args.backend_url}")
    print(f"  Live Forward:  {args.enable_apnea_detection_call}")
    print("═" * 72 + "\n")

    sensor_reader = SensorReader(bus_num=args.i2c_bus)
    influx_writer = None

    try:
        if not sensor_reader.init_sensors():
            print("[ERROR] No I2C sensors detected. Check wiring and run: i2cdetect -y 3")
            return 1

        sensor_reader.start()

        influx_writer = InfluxWriter(
            url=args.influx_url,
            token=args.influx_token,
            org=args.influx_org,
            bucket=args.influx_bucket,
            patient_id=args.patient_id,
            incubator_id=args.incubator_id,
            insecure=args.insecure,
        )
        influx_writer.health_check()

        print("[RUNNING] Writing to InfluxDB. Press Ctrl+C to stop.\n")

        while not stop_event.is_set():
            time.sleep(max(0.1, args.write_interval))
            reading = sensor_reader.get_latest_reading()
            reading["bus_num"] = args.i2c_bus

            # Optional Backend Live Apnea Forwarding
            if args.enable_apnea_detection_call:
                threading.Thread(
                    target=post_live_apnea_detection,
                    args=(reading, args.patient_id, args.backend_url, args.api_timeout, True),
                    daemon=True,
                ).start()

            # Write to InfluxDB
            try:
                wrote = influx_writer.write_reading(reading)
                print(format_reading(reading, wrote_points=wrote))
            except Exception as exc:
                print(format_reading(reading, wrote_points=0))

        print("\n[STOPPING] Ctrl+C received. Cleaning up...")
        return 0

    finally:
        sensor_reader.stop()
        if influx_writer is not None:
            influx_writer.close()
        print("[DONE] Stopped safely.")


if __name__ == "__main__":
    sys.exit(main())
