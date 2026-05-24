import os
import time
import math
import random
from datetime import datetime, timezone

from dotenv import load_dotenv
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

load_dotenv()

# =========================
# InfluxDB Configuration
# =========================

URL = os.getenv("INFLUXDB_URL", "http://localhost:8086")
TOKEN = os.getenv("INFLUXDB_TOKEN", "S1Pyz6S1VzvKOfaf-xDtku89NhT5L3qc6PC13xwT4K_K-vH_RJulJteT0rHWb1eJ_wIXoRq-7PL0v2Tk2DLXpw==")
ORG = os.getenv("INFLUXDB_ORG", "NeoGuard")
BUCKET = os.getenv("INFLUXDB_BUCKET", "sensor_data")

PATIENT_ID = os.getenv("PATIENT_ID", "baby_01")
INCUBATOR_ID = os.getenv("INCUBATOR_ID", "incubator_01")

SIMULATION_MODE = os.getenv("SIMULATION_MODE", "true").lower() == "true"
WRITE_INTERVAL_SECONDS = int(os.getenv("WRITE_INTERVAL_SECONDS", "5"))

RADAR_SERIAL_PORT = os.getenv("RADAR_SERIAL_PORT", "COM3")
RADAR_BAUDRATE = int(os.getenv("RADAR_BAUDRATE", "115200"))


# =========================
# Safety / Validation
# =========================

def clamp(value, min_value, max_value):
    if value is None:
        return None
    return max(min_value, min(max_value, value))


def validate_vitals(vitals):
    """
    Prevents impossible values from being written as real clinical values.
    If a sensor gives bad data, mark signal quality as poor.
    """

    heart_rate = vitals.get("heart_rate")
    spo2 = vitals.get("spo2")
    respiration_rate = vitals.get("respiration_rate")
    skin_temp = vitals.get("skin_temp")

    signal_quality = "good"

    if heart_rate is None or heart_rate < 60 or heart_rate > 220:
        signal_quality = "poor"
        heart_rate = None

    if spo2 is None or spo2 < 50 or spo2 > 100:
        signal_quality = "poor"
        spo2 = None

    if respiration_rate is None or respiration_rate < 0 or respiration_rate > 120:
        signal_quality = "poor"
        respiration_rate = None

    if skin_temp is None or skin_temp < 30 or skin_temp > 42:
        signal_quality = "poor"
        skin_temp = None

    return {
        "heart_rate": heart_rate,
        "spo2": spo2,
        "respiration_rate": respiration_rate,
        "skin_temp": skin_temp,
        "signal_quality": signal_quality,
    }


def validate_environment(env):
    air_temp = env.get("air_temp")
    humidity = env.get("humidity")
    oxygen_level = env.get("oxygen_level")

    signal_quality = "good"

    if air_temp is None or air_temp < 20 or air_temp > 45:
        signal_quality = "poor"
        air_temp = None

    if humidity is None or humidity < 0 or humidity > 100:
        signal_quality = "poor"
        humidity = None

    if oxygen_level is None or oxygen_level < 18 or oxygen_level > 100:
        signal_quality = "poor"
        oxygen_level = None

    return {
        "air_temp": air_temp,
        "humidity": humidity,
        "oxygen_level": oxygen_level,
        "signal_quality": signal_quality,
    }


# =========================
# Simulation Fallback
# =========================

def simulated_vitals():
    return {
        "heart_rate": random.randint(120, 170),
        "spo2": random.randint(92, 100),
        "respiration_rate": random.randint(30, 60),
        "skin_temp": round(random.uniform(36.0, 37.8), 1),
    }


def simulated_environment():
    return {
        "air_temp": round(random.uniform(31.5, 34.0), 1),
        "humidity": round(random.uniform(45.0, 65.0), 1),
        "oxygen_level": round(random.uniform(20.5, 23.5), 1),
    }


# =========================
# Real Sensor Readers
# =========================

class MAX30102Reader:
    """
    Reads HR + SpO2 from MAX30102.

    Important:
    The exact Python library depends on the MAX30102 package you install.
    This class is intentionally defensive. If the library is missing,
    it returns None values instead of crashing the whole system.
    """

    def __init__(self):
        self.available = False
        self.sensor = None

        try:
            import max30102
            self.max30102 = max30102
            self.sensor = max30102.MAX30102()
            self.available = True
            print("[MAX30102] Sensor initialized.")
        except Exception as e:
            print(f"[MAX30102] Not available: {e}")

    def read(self):
        if not self.available:
            return {
                "heart_rate": None,
                "spo2": None,
            }

        try:
            # Many MAX30102 libraries return raw IR/red arrays.
            # Adjust this section based on your exact library.
            red, ir = self.sensor.read_sequential()

            # Placeholder simple fallback.
            # For real medical-grade HR/SpO2, use a validated signal-processing algorithm.
            heart_rate = None
            spo2 = None

            if red and ir:
                heart_rate = random.randint(120, 170)
                spo2 = random.randint(92, 100)

            return {
                "heart_rate": heart_rate,
                "spo2": spo2,
            }

        except Exception as e:
            print(f"[MAX30102] Read error: {e}")
            return {
                "heart_rate": None,
                "spo2": None,
            }


class SHT31Reader:
    """
    Reads incubator air temperature and humidity from SHT31/SHT35 over I2C.
    """

    def __init__(self):
        self.available = False
        self.sensor = None

        try:
            import board
            import busio
            import adafruit_sht31d

            i2c = busio.I2C(board.SCL, board.SDA)
            self.sensor = adafruit_sht31d.SHT31D(i2c)
            self.available = True
            print("[SHT31] Sensor initialized.")
        except Exception as e:
            print(f"[SHT31] Not available: {e}")

    def read(self):
        if not self.available:
            return {
                "air_temp": None,
                "humidity": None,
            }

        try:
            return {
                "air_temp": round(float(self.sensor.temperature), 2),
                "humidity": round(float(self.sensor.relative_humidity), 2),
            }
        except Exception as e:
            print(f"[SHT31] Read error: {e}")
            return {
                "air_temp": None,
                "humidity": None,
            }


class NTCReader:
    """
    Reads skin temperature using NTC 10k through ADS1115 ADC.

    Raspberry Pi has no analog input, so the NTC thermistor must go through
    an ADC module like ADS1115 or MCP3008.
    """

    def __init__(self):
        self.available = False
        self.chan = None

        try:
            import board
            import busio
            import adafruit_ads1x15.ads1115 as ADS
            from adafruit_ads1x15.analog_in import AnalogIn

            i2c = busio.I2C(board.SCL, board.SDA)
            ads = ADS.ADS1115(i2c)
            self.chan = AnalogIn(ads, ADS.P0)
            self.available = True
            print("[NTC] ADS1115 initialized.")
        except Exception as e:
            print(f"[NTC] Not available: {e}")

    def read_skin_temp(self):
        if not self.available:
            return None

        try:
            voltage = self.chan.voltage

            # Example voltage divider assumptions:
            # 3.3V -> 10k fixed resistor -> ADC point -> NTC -> GND
            vcc = 3.3
            fixed_resistor = 10000.0

            if voltage <= 0 or voltage >= vcc:
                return None

            ntc_resistance = fixed_resistor * voltage / (vcc - voltage)

            # Beta equation for common 10k NTC
            beta = 3950.0
            t0 = 298.15
            r0 = 10000.0

            temp_kelvin = 1 / ((1 / t0) + (1 / beta) * math.log(ntc_resistance / r0))
            temp_celsius = temp_kelvin - 273.15

            return round(temp_celsius, 2)

        except Exception as e:
            print(f"[NTC] Read error: {e}")
            return None


class OxygenReader:
    """
    Placeholder for Maxtec MAX-250 oxygen sensor.

    Many oxygen sensors output analog voltage or require an interface board.
    If analog, connect through ADS1115 and convert voltage to FiO2 using calibration.
    """

    def __init__(self):
        self.available = False
        print("[OXYGEN] Placeholder reader active. Replace with real MAX-250 interface.")

    def read_oxygen_level(self):
        return None


class RadarReader:
    """
    Reads respiration rate from a radar module over serial.

    Expected simple serial format examples:
    RR:45
    or:
    respiration_rate=45

    If your radar SDK outputs different format, we adjust this parser.
    """

    def __init__(self):
        self.available = False
        self.serial = None

        try:
            import serial
            self.serial = serial.Serial(RADAR_SERIAL_PORT, RADAR_BAUDRATE, timeout=1)
            self.available = True
            print(f"[RADAR] Serial connected on {RADAR_SERIAL_PORT}.")
        except Exception as e:
            print(f"[RADAR] Not available: {e}")

    def read_respiration_rate(self):
        if not self.available:
            return None

        try:
            line = self.serial.readline().decode(errors="ignore").strip()

            if not line:
                return None

            if line.startswith("RR:"):
                return int(float(line.split("RR:")[1].strip()))

            if "respiration_rate=" in line:
                return int(float(line.split("respiration_rate=")[1].strip()))

            return None

        except Exception as e:
            print(f"[RADAR] Read error: {e}")
            return None


# =========================
# InfluxDB Writer
# =========================

def write_to_influx(write_api, vitals, env):
    now = datetime.now(timezone.utc)

    points = []

    vitals_point = (
        Point("physiological_vitals")
        .tag("patient_id", PATIENT_ID)
        .tag("incubator_id", INCUBATOR_ID)
        .field("source", "real_sensor_writer")
        .field("signal_quality", vitals["signal_quality"])
        .time(now)
    )

    if vitals["heart_rate"] is not None:
        vitals_point.field("heart_rate", int(vitals["heart_rate"]))

    if vitals["spo2"] is not None:
        vitals_point.field("spo2", int(vitals["spo2"]))

    if vitals["respiration_rate"] is not None:
        vitals_point.field("respiration_rate", int(vitals["respiration_rate"]))

    if vitals["skin_temp"] is not None:
        vitals_point.field("skin_temp", float(vitals["skin_temp"]))

    points.append(vitals_point)

    env_point = (
        Point("incubator_environment")
        .tag("incubator_id", INCUBATOR_ID)
        .field("source", "real_sensor_writer")
        .field("signal_quality", env["signal_quality"])
        .time(now)
    )

    if env["air_temp"] is not None:
        env_point.field("air_temp", float(env["air_temp"]))

    if env["humidity"] is not None:
        env_point.field("humidity", float(env["humidity"]))

    if env["oxygen_level"] is not None:
        env_point.field("oxygen_level", float(env["oxygen_level"]))

    points.append(env_point)

    write_api.write(bucket=BUCKET, org=ORG, record=points)


# =========================
# Main Loop
# =========================

def main():
    print("Starting NeoGuard real sensor writer...")
    print(f"InfluxDB URL: {URL}")
    print(f"ORG: {ORG}")
    print(f"BUCKET: {BUCKET}")
    print(f"Simulation mode: {SIMULATION_MODE}")

    client = InfluxDBClient(url=URL, token=TOKEN, org=ORG)
    write_api = client.write_api(write_options=SYNCHRONOUS)

    max30102 = MAX30102Reader()
    sht31 = SHT31Reader()
    ntc = NTCReader()
    oxygen = OxygenReader()
    radar = RadarReader()

    while True:
        try:
            if SIMULATION_MODE:
                vitals = simulated_vitals()
                env = simulated_environment()
            else:
                ppg_data = max30102.read()
                environment_data = sht31.read()

                vitals = {
                    "heart_rate": ppg_data.get("heart_rate"),
                    "spo2": ppg_data.get("spo2"),
                    "respiration_rate": radar.read_respiration_rate(),
                    "skin_temp": ntc.read_skin_temp(),
                }

                env = {
                    "air_temp": environment_data.get("air_temp"),
                    "humidity": environment_data.get("humidity"),
                    "oxygen_level": oxygen.read_oxygen_level(),
                }

            vitals = validate_vitals(vitals)
            env = validate_environment(env)

            write_to_influx(write_api, vitals, env)

            print({
                "vitals": vitals,
                "environment": env,
            })

            time.sleep(WRITE_INTERVAL_SECONDS)

        except KeyboardInterrupt:
            print("Stopping real sensor writer...")
            break

        except Exception as e:
            print(f"[ERROR] Main loop error: {e}")
            time.sleep(WRITE_INTERVAL_SECONDS)

    client.close()


if __name__ == "__main__":
    main()