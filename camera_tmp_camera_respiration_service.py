"""
Camera Respiration Service — CLI Wrapper & InfluxDB Writer

Wraps CameraBreathingModule with:
    - Command-line argument parsing
    - InfluxDB write support (optional, graceful degradation)
    - Console output (1 reading/second)
    - Live apnea detection integration (optional)

Usage:
    # Basic test (no InfluxDB, with GUI):
    python camera_respiration_service.py --patient-id baby_001 --marker-color red

    # Headless mode:
    python camera_respiration_service.py --patient-id baby_001 --headless

    # With InfluxDB:
    python camera_respiration_service.py --patient-id baby_001 --write-influx \\
        --influx-url http://localhost:8086 --influx-token YOUR_TOKEN \\
        --influx-org YOUR_ORG --influx-bucket neonatal

    # Color calibration:
    python camera_respiration_service.py --calibrate-color --marker-color blue

    # Force webcam (development on non-Pi machine):
    python camera_respiration_service.py --use-webcam --marker-color red
"""

import sys
import os
import json
import time
import signal
import logging
import argparse
from datetime import datetime, timezone

# Add parent to path so we can import sibling modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from camera_breathing_module import CameraBreathingModule

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════
#  InfluxDB Writer (standalone — no dependency on backend.config)
# ═══════════════════════════════════════════════════════════════

class CameraInfluxWriter:
    """
    Writes camera respiration readings to InfluxDB.

    Uses explicit connection parameters (does not depend on backend.config)
    so the camera module can run standalone on the Raspberry Pi.
    """

    def __init__(self, url: str, token: str, org: str, bucket: str):
        self.url = url
        self.token = token
        self.org = org
        self.bucket = bucket
        self._client = None
        self._write_api = None
        self._connected = False

    def connect(self):
        """Attempt to connect to InfluxDB. Returns True on success."""
        try:
            from influxdb_client import InfluxDBClient
            from influxdb_client.client.write_api import SYNCHRONOUS

            self._client = InfluxDBClient(
                url=self.url, token=self.token, org=self.org
            )
            self._write_api = self._client.write_api(write_options=SYNCHRONOUS)

            # Quick health check
            health = self._client.health()
            if health.status == "pass":
                self._connected = True
                logger.info(f"InfluxDB connected: {self.url}")
                return True
            else:
                logger.warning(f"InfluxDB health check status: {health.status}")
                self._connected = False
                return False

        except ImportError:
            logger.warning(
                "influxdb-client not installed. "
                "Install with: pip install influxdb-client"
            )
            return False
        except Exception as e:
            logger.warning(f"Cannot connect to InfluxDB at {self.url}: {e}")
            self._connected = False
            return False

    def write_reading(self, reading: dict):
        """
        Write a camera respiration reading to InfluxDB.

        Measurement: camera_respiration
        Tags: patient_id, sensor_id, signal_quality
        Fields: all numeric/boolean values
        """
        if not self._connected or self._write_api is None:
            return False

        try:
            from influxdb_client import Point

            point = (
                Point("camera_respiration")
                .tag("patient_id", reading.get("patient_id", "unknown"))
                .tag("sensor_id", reading.get("sensor_id", "camera_rr_01"))
                .tag("signal_quality", reading.get("signal_quality", "unknown"))
            )

            # ── Numeric fields ──
            float_fields = [
                "marker_y", "movement_signal", "smoothed_signal",
                "rr_instant", "mean_rr", "min_rr", "max_rr", "std_rr",
                "mean_ibi", "std_ibi",
                "time_since_last_breath_sec", "max_pause_sec",
                "total_pause_duration_sec", "signal_quality_score",
            ]
            for field in float_fields:
                val = reading.get(field)
                if val is not None:
                    point = point.field(field, float(val))

            # ── Integer fields ──
            int_fields = [
                "num_breaths",
                "pause_count_10s", "pause_count_20s", "pause_count_30s",
                "has_pause_10s", "has_pause_20s", "has_pause_30s",
            ]
            for field in int_fields:
                val = reading.get(field)
                if val is not None:
                    point = point.field(field, int(val))

            # ── Boolean fields ──
            bool_fields = ["breathing_detected", "motion_artifact_flag"]
            for field in bool_fields:
                val = reading.get(field)
                if val is not None:
                    point = point.field(field, bool(val))

            self._write_api.write(bucket=self.bucket, org=self.org, record=point)
            return True

        except Exception as e:
            logger.error(f"InfluxDB write error: {e}")
            return False

    def close(self):
        """Close the InfluxDB connection."""
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None
            self._write_api = None
            self._connected = False


# ═══════════════════════════════════════════════════════════════
#  Live Apnea Detection (optional integration)
# ═══════════════════════════════════════════════════════════════

def _try_live_apnea_detection(reading: dict) -> dict | None:
    """
    Attempt to run live apnea detection using detect_apnea_live().
    Returns detection result dict or None if the function is not available.
    """
    try:
        from apnea_service import detect_apnea_live
        result = detect_apnea_live(camera_reading=reading, ppg_reading=None)
        return result
    except ImportError:
        return None
    except Exception as e:
        logger.debug(f"Live apnea detection error: {e}")
        return None


# ═══════════════════════════════════════════════════════════════
#  Console Output Formatting
# ═══════════════════════════════════════════════════════════════

def _format_reading_for_console(reading: dict, detection: dict | None = None) -> str:
    """Format a reading dictionary for clean console output."""
    lines = []
    lines.append("=" * 70)
    lines.append(f"  Camera Respiration | {reading.get('timestamp', '?')}")
    lines.append(f"  Patient: {reading.get('patient_id')}  |  Sensor: {reading.get('sensor_id')}")
    lines.append("-" * 70)

    # Signal
    quality = reading.get("signal_quality", "?")
    quality_icon = {"good": "✓", "moderate": "~", "bad": "✗"}.get(quality, "?")
    breathing = "YES" if reading.get("breathing_detected") else "NO"
    lines.append(
        f"  Signal: {quality_icon} {quality} "
        f"(score={reading.get('signal_quality_score', 0):.1f})  |  "
        f"Breathing: {breathing}  |  "
        f"Artifact: {'YES' if reading.get('motion_artifact_flag') else 'no'}"
    )

    # Respiratory rates
    lines.append(
        f"  RR instant: {reading.get('rr_instant', 0):.0f}  |  "
        f"mean: {reading.get('mean_rr', 0):.0f}  |  "
        f"range: [{reading.get('min_rr', 0):.0f} - {reading.get('max_rr', 0):.0f}]  |  "
        f"std: {reading.get('std_rr', 0):.1f}"
    )

    # Breath intervals
    lines.append(
        f"  IBI mean: {reading.get('mean_ibi', 0):.2f}s  |  "
        f"std: {reading.get('std_ibi', 0):.2f}s  |  "
        f"breaths: {reading.get('num_breaths', 0)}"
    )

    # Pauses
    pause = reading.get("time_since_last_breath_sec", 0)
    pause_marker = ""
    if pause >= 30:
        pause_marker = "  *** CRITICAL ***"
    elif pause >= 20:
        pause_marker = "  ** APNEA **"
    elif pause >= 10:
        pause_marker = "  * WARNING *"

    lines.append(
        f"  Time since breath: {pause:.1f}s{pause_marker}  |  "
        f"max pause: {reading.get('max_pause_sec', 0):.1f}s"
    )
    lines.append(
        f"  Pause counts (10/20/30s): "
        f"{reading.get('pause_count_10s', 0)} / "
        f"{reading.get('pause_count_20s', 0)} / "
        f"{reading.get('pause_count_30s', 0)}  |  "
        f"total: {reading.get('total_pause_duration_sec', 0):.1f}s"
    )

    # Position
    lines.append(
        f"  Marker y: {reading.get('marker_y', 0):.0f}  |  "
        f"movement: {reading.get('movement_signal', 0):.1f}  |  "
        f"smoothed: {reading.get('smoothed_signal', 0):.0f}"
    )

    # Live apnea detection result (if available)
    if detection is not None:
        det_class = detection.get("final_detection_class", "?")
        severity = detection.get("severity", "?")
        reasons = detection.get("reasons", [])
        reason_str = reasons[0] if reasons else "—"
        det_icon = {
            "no_apnea": "✓",
            "warning_pause": "⚠",
            "cardiorespiratory_warning": "⚠",
            "apnea_event": "⛔",
            "critical_event": "🚨",
        }.get(det_class, "?")
        lines.append("-" * 70)
        lines.append(f"  DETECTION: {det_icon} {det_class} ({severity})")
        lines.append(f"  Reason: {reason_str}")

    lines.append("=" * 70)
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════
#  Main Entry Point
# ═══════════════════════════════════════════════════════════════

def build_arg_parser():
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Camera-Based Respiratory Module for Neonatal Incubator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic test with GUI:
  python camera_respiration_service.py --patient-id baby_001 --marker-color red

  # Headless with InfluxDB:
  python camera_respiration_service.py --patient-id baby_001 --headless --write-influx \\
      --influx-url http://localhost:8086 --influx-token TOKEN --influx-org ORG --influx-bucket neonatal

  # Color calibration:
  python camera_respiration_service.py --calibrate-color --marker-color blue
        """
    )

    # Patient / sensor
    parser.add_argument("--patient-id", type=str, default="baby_001",
                        help="Patient identifier (default: baby_001)")
    parser.add_argument("--marker-color", type=str, default="red",
                        choices=["red", "blue", "green"],
                        help="Color of the marker to track (default: red)")

    # Display
    parser.add_argument("--headless", action="store_true",
                        help="Run without GUI visualization window")
    parser.add_argument("--calibrate-color", action="store_true",
                        help="Show HSV color mask for tuning marker detection")

    # Camera
    parser.add_argument("--use-webcam", action="store_true",
                        help="Force OpenCV webcam instead of Picamera2")

    # InfluxDB
    parser.add_argument("--write-influx", action="store_true",
                        help="Enable writing to InfluxDB")
    parser.add_argument("--influx-url", type=str, default="http://localhost:8086",
                        help="InfluxDB URL (default: http://localhost:8086)")
    parser.add_argument("--influx-token", type=str, default="",
                        help="InfluxDB authentication token")
    parser.add_argument("--influx-org", type=str, default="",
                        help="InfluxDB organization")
    parser.add_argument("--influx-bucket", type=str, default="neonatal",
                        help="InfluxDB bucket name (default: neonatal)")

    # Output
    parser.add_argument("--json-output", action="store_true",
                        help="Print raw JSON instead of formatted output")
    parser.add_argument("--enable-detection", action="store_true",
                        help="Run live apnea detection on each reading")

    return parser


def main():
    """Main entry point for the camera respiration service."""
    parser = build_arg_parser()
    args = parser.parse_args()

    # ── Logging setup ──
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    # ── Color calibration mode ──
    if args.calibrate_color:
        module = CameraBreathingModule(
            patient_id=args.patient_id,
            marker_color=args.marker_color,
            headless=False,
            use_webcam=args.use_webcam,
        )
        module.run_color_calibration()
        return

    # ── InfluxDB setup ──
    influx_writer = None
    if args.write_influx:
        influx_writer = CameraInfluxWriter(
            url=args.influx_url,
            token=args.influx_token,
            org=args.influx_org,
            bucket=args.influx_bucket,
        )
        if influx_writer.connect():
            print(f"[InfluxDB] Connected to {args.influx_url}")
        else:
            print(f"[InfluxDB] WARNING: Cannot connect to {args.influx_url}")
            print("[InfluxDB] Continuing without InfluxDB — console output only.")
            influx_writer = None

    # ── Reading callback ──
    write_count = [0]  # Mutable counter for closure

    def on_reading(reading: dict):
        """Called every second with a new reading."""
        # Write to InfluxDB
        if influx_writer is not None:
            success = influx_writer.write_reading(reading)
            if success:
                write_count[0] += 1
                if write_count[0] % 30 == 1:
                    logger.info(f"InfluxDB writes: {write_count[0]}")

        # Live apnea detection
        detection = None
        if args.enable_detection:
            detection = _try_live_apnea_detection(reading)

        # Console output
        if args.json_output:
            output = reading.copy()
            if detection is not None:
                output["_detection"] = {
                    "class": detection.get("final_detection_class"),
                    "severity": detection.get("severity"),
                    "reasons": detection.get("reasons"),
                }
            print(json.dumps(output, default=str))
        else:
            print(_format_reading_for_console(reading, detection))

    # ── Create and run camera module ──
    module = CameraBreathingModule(
        patient_id=args.patient_id,
        marker_color=args.marker_color,
        headless=args.headless,
        use_webcam=args.use_webcam,
        on_reading_callback=on_reading,
    )

    # Handle Ctrl+C gracefully
    def signal_handler(sig, frame):
        print("\n[STOPPING] Shutting down...")
        module.stop()

    signal.signal(signal.SIGINT, signal_handler)

    # ── Header ──
    print("\n" + "=" * 70)
    print("  CAMERA-BASED RESPIRATORY MODULE")
    print("  Neonatal Incubator Decision-Support System")
    print("=" * 70)
    print(f"  Patient ID:    {args.patient_id}")
    print(f"  Marker color:  {args.marker_color}")
    print(f"  Headless:      {args.headless}")
    print(f"  Camera:        {'Webcam (forced)' if args.use_webcam else 'Picamera2 (auto)'}")
    print(f"  InfluxDB:      {'Enabled' if influx_writer else 'Disabled'}")
    print(f"  Detection:     {'Enabled' if args.enable_detection else 'Disabled'}")
    print("=" * 70)

    # ── Calibration ──
    print("\nStarting calibration...")
    if not module.calibrate():
        print("\n[ERROR] Calibration failed. Exiting.")
        if influx_writer:
            influx_writer.close()
        sys.exit(1)

    # ── Run ──
    try:
        module.run()
    finally:
        if influx_writer:
            influx_writer.close()
            print(f"\n[InfluxDB] Total writes: {write_count[0]}")
        print("[DONE] Camera respiration service stopped.")


if __name__ == "__main__":
    main()
