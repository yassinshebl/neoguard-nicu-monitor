"""
Camera-Based Breathing Module — Marker Tracking & Respiratory Feature Extraction

This module replaces the old radar-based respiratory rate source with a Raspberry Pi
camera that tracks a colored marker (on a servo-actuated stick simulating chest rise/fall).

Architecture:
    Camera → Marker y-position → Smoothed signal → Breath cycle detection → RR / pause features

The module does NOT diagnose apnea. It only extracts respiratory movement features.
Apnea detection is handled by the rule-based detector in apnea_service.py.

Designed for:
    - Raspberry Pi with Picamera2 (primary)
    - Any machine with USB webcam via OpenCV (fallback for development/testing)
"""

import time
import threading
import logging
import collections
import numpy as np
import cv2
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════
#  HSV Color Ranges for Marker Detection
# ═══════════════════════════════════════════════════════════════
# These ranges work under typical indoor lighting.
# Use --calibrate-color mode to tune for your environment.

MARKER_HSV_RANGES = {
    "red": [
        # Red wraps around the hue wheel — needs two ranges
        {"lower": np.array([0, 120, 70]), "upper": np.array([10, 255, 255])},
        {"lower": np.array([170, 120, 70]), "upper": np.array([180, 255, 255])},
    ],
    "blue": [
        {"lower": np.array([100, 120, 70]), "upper": np.array([130, 255, 255])},
    ],
    "green": [
        {"lower": np.array([35, 120, 70]), "upper": np.array([85, 255, 255])},
    ],
}

# ═══════════════════════════════════════════════════════════════
#  Configuration Constants
# ═══════════════════════════════════════════════════════════════

# Calibration
REST_CALIBRATION_SEC = 3.0          # Duration of rest (servo still) calibration
MOVEMENT_CALIBRATION_SEC = 15.0     # Duration of movement calibration
MIN_MOVEMENT_THRESHOLD_PX = 5      # Minimum movement threshold in pixels
MOVEMENT_THRESHOLD_RATIO = 0.30    # Fraction of normal amplitude for threshold

# Signal processing
SMOOTHING_WINDOW = 5                # Moving average window for smoothing y-position
MIN_BREATH_CYCLE_SEC = 0.3          # Minimum time between breath peaks (ignore faster)
MAX_BREATH_CYCLE_SEC = 15.0         # Maximum time for a single breath cycle

# Feature calculation
FEATURE_WINDOW_SEC = 4.0            # Rolling window for RR statistics (seconds)
BREATH_HISTORY_SIZE = 300           # Max breath timestamps to keep

# Signal quality
MARKER_LOST_TIMEOUT_SEC = 2.0       # Seconds without marker → bad signal
GOOD_QUALITY_MIN_BREATHS = 3        # Need at least this many breaths for "good" quality

# Frame capture
TARGET_FPS = 30                     # Target frames per second
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480


class CameraBreathingModule:
    """
    Tracks a colored marker via camera to extract respiratory movement features.

    Usage:
        module = CameraBreathingModule(patient_id="baby_001", marker_color="red")
        module.calibrate()
        module.run()  # Blocks — call in a thread or use get_latest_reading() from another thread

    Thread-safe access to latest reading:
        reading = module.get_latest_reading()
    """

    def __init__(
        self,
        patient_id: str = "baby_001",
        marker_color: str = "red",
        headless: bool = False,
        use_webcam: bool = False,
        on_reading_callback=None,
    ):
        """
        Args:
            patient_id: Identifier for the patient/simulation.
            marker_color: Color of the marker to track ("red", "blue", "green").
            headless: If True, do not show visualization window.
            use_webcam: If True, force OpenCV webcam instead of Picamera2.
            on_reading_callback: Optional callable(dict) invoked each second with new reading.
        """
        self.patient_id = patient_id
        self.marker_color = marker_color.lower()
        self.headless = headless
        self.use_webcam = use_webcam
        self.on_reading_callback = on_reading_callback
        self.frame_format = "BGR"  # Will be set properly in _open_camera()

        if self.marker_color not in MARKER_HSV_RANGES:
            raise ValueError(
                f"Unsupported marker color '{marker_color}'. "
                f"Choose from: {list(MARKER_HSV_RANGES.keys())}"
            )

        # Camera handle
        self._camera = None
        self._picamera2 = None  # Picamera2 instance (if used)

        # Calibration state
        self.calibrated = False
        self.rest_y = None                  # Resting y-position of marker
        self.normal_amplitude = None        # Normal peak-to-peak amplitude
        self.movement_threshold = MIN_MOVEMENT_THRESHOLD_PX

        # Signal buffers
        self._raw_y_buffer = collections.deque(maxlen=TARGET_FPS * 120)   # 2 min of raw y
        self._raw_t_buffer = collections.deque(maxlen=TARGET_FPS * 120)   # Timestamps
        self._smoothed_buffer = collections.deque(maxlen=TARGET_FPS * 120)

        # Breath detection state
        self._breath_timestamps = collections.deque(maxlen=BREATH_HISTORY_SIZE)
        self._last_breath_time = None
        self._prev_direction = None   # "up" or "down"
        self._prev_crossing_time = None
        self._prev_extreme_y = None
        self._half_cycle_count = 0

        # Pause tracking
        self._pause_durations = collections.deque(maxlen=200)  # Completed pauses

        # Signal quality tracking
        self._last_marker_seen_time = None
        self._marker_visible = False
        self._frames_since_marker = 0
        self._total_frames = 0
        self._detected_frames = 0

        # Latest reading (thread-safe)
        self._latest_reading = None
        self._reading_lock = threading.Lock()

        # Control
        self._running = False
        self._last_output_time = 0.0

    # ─── Camera Setup ───────────────────────────────────────────

    def _open_camera(self):
        """Open camera — Picamera2 if available, else OpenCV webcam."""
        if not self.use_webcam:
            try:
                from picamera2 import Picamera2
                self._picamera2 = Picamera2()
                config = self._picamera2.create_preview_configuration(
                    main={"size": (CAMERA_WIDTH, CAMERA_HEIGHT), "format": "RGB888"}
                )
                self._picamera2.configure(config)
                self._picamera2.start()
                self.frame_format = "BGR"  # Picamera2 RGB888 delivers BGR byte order on Pi (libcamera quirk)
                time.sleep(1.0)  # Let camera warm up
                logger.info("Picamera2 opened (frame_format=BGR).")
                return
            except (ImportError, Exception) as e:
                logger.warning(f"Picamera2 not available ({e}), falling back to webcam.")

        # OpenCV webcam fallback
        self._camera = cv2.VideoCapture(0)
        if not self._camera.isOpened():
            raise RuntimeError("Cannot open webcam. Check camera connection.")
        self._camera.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
        self._camera.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
        self.frame_format = "BGR"  # OpenCV webcam delivers BGR order
        time.sleep(0.5)
        logger.info("OpenCV webcam opened (frame_format=BGR).")

    def _read_frame(self):
        """
        Read a single frame from the camera.

        Returns numpy array in the camera's native color order
        (RGB for Picamera2, BGR for OpenCV webcam), or None on failure.
        The color order is tracked by self.frame_format.
        """
        if self._picamera2 is not None:
            try:
                return self._picamera2.capture_array()  # RGB order
            except Exception as e:
                logger.error(f"Picamera2 capture error: {e}")
                return None
        elif self._camera is not None:
            ret, frame = self._camera.read()
            return frame if ret else None  # BGR order
        return None

    def _close_camera(self):
        """Release camera resources."""
        if self._picamera2 is not None:
            try:
                self._picamera2.stop()
                self._picamera2.close()
            except Exception:
                pass
            self._picamera2 = None
        if self._camera is not None:
            self._camera.release()
            self._camera = None

    # ─── Marker Detection ───────────────────────────────────────

    def _detect_marker(self, frame):
        """
        Detect the colored marker in a frame using HSV color masking.
        Handles both RGB (Picamera2) and BGR (webcam) input via self.frame_format.

        Returns:
            (x, y, radius) of the largest matching contour center, or None if not found.
        """
        if self.frame_format == "RGB":
            hsv = cv2.cvtColor(frame, cv2.COLOR_RGB2HSV)
        else:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

        # Build combined mask for this color
        ranges = MARKER_HSV_RANGES[self.marker_color]
        mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
        for r in ranges:
            mask |= cv2.inRange(hsv, r["lower"], r["upper"])

        # Clean up noise
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=2)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)

        # Find contours
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        if not contours:
            return None

        # Take the largest contour
        largest = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(largest)

        # Minimum area filter (ignore tiny noise)
        if area < 100:
            return None

        # Get center using minimum enclosing circle
        ((cx, cy), radius) = cv2.minEnclosingCircle(largest)

        if radius < 3:
            return None

        return (int(cx), int(cy), int(radius))

    # ─── Calibration ────────────────────────────────────────────

    def calibrate(self):
        """
        Run two-phase calibration:
            Phase 1 (rest):     Servo still → compute rest_y
            Phase 2 (movement): Servo moving normally → compute normal_amplitude + threshold

        Returns True if calibration succeeded.
        """
        self._open_camera()
        logger.info("=" * 50)
        logger.info("CALIBRATION STARTING")
        logger.info("=" * 50)

        # ── Phase 1: Rest calibration ──
        logger.info(f"Phase 1: REST calibration ({REST_CALIBRATION_SEC}s) — keep servo STILL")
        print(f"\n[CALIBRATION] Phase 1: Keep the servo STILL for {REST_CALIBRATION_SEC} seconds...")

        rest_ys = []
        start = time.time()
        while time.time() - start < REST_CALIBRATION_SEC:
            frame = self._read_frame()
            if frame is None:
                continue
            result = self._detect_marker(frame)
            if result is not None:
                _, y, _ = result
                rest_ys.append(y)

            if not self.headless:
                self._show_calibration_frame(frame, result, "REST — Keep servo still")
            time.sleep(1.0 / TARGET_FPS)

        if len(rest_ys) < 5:
            logger.error("Rest calibration failed — marker not detected enough times.")
            print("[CALIBRATION FAILED] Marker not detected during rest phase.")
            return False

        self.rest_y = float(np.mean(rest_ys))
        rest_std = float(np.std(rest_ys))
        logger.info(f"Rest calibration: rest_y = {self.rest_y:.1f} px (std = {rest_std:.1f})")
        print(f"[CALIBRATION] rest_y = {self.rest_y:.1f} px")

        # ── Phase 2: Movement calibration ──
        logger.info(f"Phase 2: MOVEMENT calibration ({MOVEMENT_CALIBRATION_SEC}s) — move servo NORMALLY")
        print(f"\n[CALIBRATION] Phase 2: Move the servo NORMALLY for {MOVEMENT_CALIBRATION_SEC} seconds...")

        move_ys = []
        start = time.time()
        while time.time() - start < MOVEMENT_CALIBRATION_SEC:
            frame = self._read_frame()
            if frame is None:
                continue
            result = self._detect_marker(frame)
            if result is not None:
                _, y, _ = result
                move_ys.append(y)

            if not self.headless:
                self._show_calibration_frame(frame, result, "MOVEMENT — Move servo normally")
            time.sleep(1.0 / TARGET_FPS)

        if len(move_ys) < 20:
            logger.error("Movement calibration failed — not enough marker detections.")
            print("[CALIBRATION FAILED] Marker not detected enough during movement phase.")
            return False

        # Compute normal amplitude (peak-to-peak range of y-positions)
        move_arr = np.array(move_ys)
        self.normal_amplitude = float(np.max(move_arr) - np.min(move_arr))

        # Calculate movement threshold
        self.movement_threshold = max(
            MIN_MOVEMENT_THRESHOLD_PX,
            MOVEMENT_THRESHOLD_RATIO * self.normal_amplitude
        )

        self.calibrated = True
        logger.info(
            f"Movement calibration: amplitude = {self.normal_amplitude:.1f} px, "
            f"threshold = {self.movement_threshold:.1f} px"
        )
        print(f"[CALIBRATION] normal_amplitude = {self.normal_amplitude:.1f} px")
        print(f"[CALIBRATION] movement_threshold = {self.movement_threshold:.1f} px")
        print("[CALIBRATION] ✓ Calibration complete!\n")

        return True

    def _show_calibration_frame(self, frame, marker_result, phase_text):
        """Show calibration visualization frame."""
        # Convert to BGR for cv2.imshow() if frame is RGB
        if self.frame_format == "RGB":
            display = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        else:
            display = frame.copy()
        cv2.putText(display, f"CALIBRATION: {phase_text}", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        if marker_result is not None:
            x, y, r = marker_result
            cv2.circle(display, (x, y), r, (0, 255, 0), 2)
            cv2.circle(display, (x, y), 3, (0, 0, 255), -1)
            cv2.putText(display, f"y={y}", (x + r + 5, y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        else:
            cv2.putText(display, "MARKER NOT FOUND", (10, 60),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
        cv2.imshow("Camera Breathing Module — Calibration", display)
        cv2.waitKey(1)

    # ─── Signal Processing ──────────────────────────────────────

    def _update_breathing_signal(self, y_position, timestamp):
        """
        Process a new y_position sample:
            1. Store raw value
            2. Compute smoothed value
            3. Compute movement signal (deviation from rest_y)
            4. Detect breath cycles via zero-crossing + threshold

        Args:
            y_position: Current marker y-coordinate (pixels, top=0)
            timestamp: Time of this sample (seconds, monotonic)
        """
        self._raw_y_buffer.append(y_position)
        self._raw_t_buffer.append(timestamp)

        # ── Smoothing (moving average) ──
        if len(self._raw_y_buffer) < SMOOTHING_WINDOW:
            smoothed = float(np.mean(list(self._raw_y_buffer)))
        else:
            recent = list(self._raw_y_buffer)[-SMOOTHING_WINDOW:]
            smoothed = float(np.mean(recent))
        self._smoothed_buffer.append(smoothed)

        # ── Movement signal (deviation from rest position) ──
        movement = smoothed - self.rest_y

        # ── Breath cycle detection via direction change ──
        # We detect when the movement signal crosses zero (rest position)
        # and the excursion exceeds the threshold.

        if abs(movement) < self.movement_threshold:
            # Below threshold — noise zone, do not update direction
            return

        current_direction = "up" if movement < 0 else "down"
        # Note: in image coordinates, y increases downward
        # So movement < 0 means marker moved UP (chest rise),
        # movement > 0 means marker moved DOWN (chest fall)

        if self._prev_direction is None:
            self._prev_direction = current_direction
            self._prev_crossing_time = timestamp
            self._prev_extreme_y = smoothed
            return

        # Direction changed → half-cycle completed
        if current_direction != self._prev_direction:
            half_cycle_duration = timestamp - self._prev_crossing_time

            # Check timing constraints
            if half_cycle_duration < MIN_BREATH_CYCLE_SEC / 2:
                # Too fast — likely noise, ignore
                return

            if half_cycle_duration > MAX_BREATH_CYCLE_SEC:
                # Too slow — not a real breath
                self._prev_direction = current_direction
                self._prev_crossing_time = timestamp
                self._prev_extreme_y = smoothed
                self._half_cycle_count = 0
                return

            # Check amplitude of this half-cycle
            if self._prev_extreme_y is not None:
                excursion = abs(smoothed - self._prev_extreme_y)
                if excursion < self.movement_threshold:
                    # Too small — noise
                    self._prev_direction = current_direction
                    self._prev_crossing_time = timestamp
                    self._prev_extreme_y = smoothed
                    return

            self._half_cycle_count += 1

            # A full breath = 2 half-cycles (up→down→up or down→up→down)
            if self._half_cycle_count >= 2:
                self._register_breath(timestamp)
                self._half_cycle_count = 0

            self._prev_direction = current_direction
            self._prev_crossing_time = timestamp
            self._prev_extreme_y = smoothed

    def _register_breath(self, timestamp):
        """Record a detected breath at the given timestamp."""
        # Check minimum interval from last breath
        if self._last_breath_time is not None:
            interval = timestamp - self._last_breath_time
            if interval < MIN_BREATH_CYCLE_SEC:
                return  # Too fast, ignore

            # Track inter-breath intervals for pause detection
            if interval >= 10.0:
                self._pause_durations.append(interval)

        self._breath_timestamps.append(timestamp)
        self._last_breath_time = timestamp

    # ─── Feature Calculation ────────────────────────────────────

    def _calculate_features(self, current_time):
        """
        Calculate all respiratory features from the current state.

        Returns:
            dict with all respiratory and quality features.
        """
        now = current_time

        # ── Assess signal quality ──
        signal_quality, signal_quality_score, motion_artifact_flag = (
            self._assess_signal_quality(now)
        )

        # ── Get current raw values ──
        marker_y = float(self._raw_y_buffer[-1]) if self._raw_y_buffer else 0.0
        smoothed = float(self._smoothed_buffer[-1]) if self._smoothed_buffer else 0.0
        movement = smoothed - self.rest_y if self.rest_y is not None else 0.0

        # ── Time since last breath ──
        if self._last_breath_time is not None:
            time_since_last_breath = now - self._last_breath_time
        else:
            # No breath detected yet — report time since start
            if self._raw_t_buffer:
                time_since_last_breath = now - self._raw_t_buffer[0]
            else:
                time_since_last_breath = 0.0

        # ── Get breaths in the feature window ──
        window_start = now - FEATURE_WINDOW_SEC
        window_breaths = [t for t in self._breath_timestamps if t >= window_start]
        num_breaths = len(window_breaths)

        # ── Calculate inter-breath intervals (IBIs) in window ──
        ibis = []
        if len(window_breaths) >= 2:
            sorted_breaths = sorted(window_breaths)
            ibis = [
                sorted_breaths[i + 1] - sorted_breaths[i]
                for i in range(len(sorted_breaths) - 1)
            ]

        # ── Respiratory Rate ──
        rr_values = []
        if ibis:
            rr_values = [60.0 / ibi for ibi in ibis if ibi > 0]

        rr_instant = rr_values[-1] if rr_values else 0.0
        mean_rr = float(np.mean(rr_values)) if rr_values else 0.0
        min_rr = float(np.min(rr_values)) if rr_values else 0.0
        max_rr = float(np.max(rr_values)) if rr_values else 0.0
        std_rr = float(np.std(rr_values)) if len(rr_values) > 1 else 0.0

        # ── IBI stats ──
        mean_ibi = float(np.mean(ibis)) if ibis else 0.0
        std_ibi = float(np.std(ibis)) if len(ibis) > 1 else 0.0

        # ── Pause features ──
        # Collect all IBIs >= 10s from the window as "pauses"
        all_pauses = [ibi for ibi in ibis if ibi >= 10.0]

        # Also check if the current ongoing gap is a pause
        ongoing_pause = time_since_last_breath if time_since_last_breath >= 10.0 else 0.0

        # Combine completed pauses with potential ongoing pause for max_pause
        all_pause_values = list(all_pauses)
        if ongoing_pause > 0:
            all_pause_values.append(ongoing_pause)

        max_pause_sec = max(all_pause_values) if all_pause_values else max(0.0, time_since_last_breath)

        pause_count_10s = sum(1 for p in all_pause_values if p >= 10.0)
        pause_count_20s = sum(1 for p in all_pause_values if p >= 20.0)
        pause_count_30s = sum(1 for p in all_pause_values if p >= 30.0)
        total_pause_duration = sum(p for p in all_pause_values if p >= 10.0)

        has_pause_10s = int(pause_count_10s > 0)
        has_pause_20s = int(pause_count_20s > 0)
        has_pause_30s = int(pause_count_30s > 0)

        # ── Breathing detected ──
        breathing_detected = (
            num_breaths >= 1
            and time_since_last_breath < 15.0
            and signal_quality != "bad"
        )

        # ── Build output dictionary ──
        reading = {
            "patient_id": self.patient_id,
            "sensor_id": "camera_rr_01",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "marker_y": round(marker_y, 1),
            "movement_signal": round(movement, 2),
            "smoothed_signal": round(smoothed, 1),
            "rr_instant": round(rr_instant, 1),
            "mean_rr": round(mean_rr, 1),
            "min_rr": round(min_rr, 1),
            "max_rr": round(max_rr, 1),
            "std_rr": round(std_rr, 2),
            "mean_ibi": round(mean_ibi, 2),
            "std_ibi": round(std_ibi, 2),
            "num_breaths": num_breaths,
            "time_since_last_breath_sec": round(time_since_last_breath, 1),
            "max_pause_sec": round(max_pause_sec, 1),
            "pause_count_10s": pause_count_10s,
            "pause_count_20s": pause_count_20s,
            "pause_count_30s": pause_count_30s,
            "total_pause_duration_sec": round(total_pause_duration, 1),
            "has_pause_10s": has_pause_10s,
            "has_pause_20s": has_pause_20s,
            "has_pause_30s": has_pause_30s,
            "breathing_detected": breathing_detected,
            "signal_quality": signal_quality,
            "signal_quality_score": signal_quality_score,
            "motion_artifact_flag": motion_artifact_flag,
        }

        return reading

    def _assess_signal_quality(self, current_time):
        """
        Assess the quality of the current signal.

        Returns:
            (signal_quality: str, signal_quality_score: float, motion_artifact_flag: bool)
        """
        # Check if marker is currently visible
        if not self._marker_visible:
            time_since_seen = (
                current_time - self._last_marker_seen_time
                if self._last_marker_seen_time is not None
                else float("inf")
            )
            if time_since_seen > MARKER_LOST_TIMEOUT_SEC:
                return ("bad", 0.0, True)

        # Check detection ratio (recent frames)
        if self._total_frames > 0:
            detection_ratio = self._detected_frames / self._total_frames
        else:
            detection_ratio = 0.0

        # Check breath count
        window_breaths = [
            t for t in self._breath_timestamps
            if t >= current_time - FEATURE_WINDOW_SEC
        ]

        if detection_ratio < 0.3:
            return ("bad", 0.0, True)
        elif detection_ratio < 0.6 or len(window_breaths) < GOOD_QUALITY_MIN_BREATHS:
            score = round(min(1.0, detection_ratio), 2)
            return ("moderate", score, False)
        else:
            return ("good", 1.0, False)

    # ─── Visualization ──────────────────────────────────────────

    def _draw_overlay(self, frame, marker_result, reading):
        """Draw visualization overlay on the frame. Returns a BGR frame for cv2.imshow()."""
        # Convert to BGR for display if frame is RGB
        if self.frame_format == "RGB":
            display = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        else:
            display = frame.copy()
        h, w = display.shape[:2]

        # ── Marker circle ──
        if marker_result is not None:
            x, y, r = marker_result
            cv2.circle(display, (x, y), r, (0, 255, 0), 2)
            cv2.circle(display, (x, y), 3, (0, 0, 255), -1)

            # Draw rest_y reference line
            if self.rest_y is not None:
                rest_y_int = int(self.rest_y)
                cv2.line(display, (0, rest_y_int), (w, rest_y_int), (255, 255, 0), 1)
                cv2.putText(display, "rest_y", (w - 60, rest_y_int - 5),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 0), 1)
        else:
            cv2.putText(display, "MARKER NOT FOUND", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

        # ── Status panel (top-right) ──
        panel_x = w - 280
        panel_y = 10
        line_h = 22

        def put_line(text, color=(255, 255, 255), line_idx=0):
            cv2.putText(display, text,
                        (panel_x, panel_y + 15 + line_idx * line_h),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)

        rr = reading.get("mean_rr", 0)
        pause = reading.get("time_since_last_breath_sec", 0)
        quality = reading.get("signal_quality", "unknown")
        breathing = reading.get("breathing_detected", False)

        put_line(f"RR: {rr:.0f} bpm", (0, 255, 0) if rr > 0 else (128, 128, 128), 0)
        put_line(f"Instant RR: {reading.get('rr_instant', 0):.0f}", (200, 200, 200), 1)
        put_line(f"Breaths (60s): {reading.get('num_breaths', 0)}", (200, 200, 200), 2)

        # Pause with color coding
        if pause >= 30:
            pause_color = (0, 0, 255)  # Red
        elif pause >= 20:
            pause_color = (0, 100, 255)  # Orange
        elif pause >= 10:
            pause_color = (0, 255, 255)  # Yellow
        else:
            pause_color = (0, 255, 0)  # Green
        put_line(f"Pause: {pause:.1f}s", pause_color, 3)

        quality_color = {
            "good": (0, 255, 0),
            "moderate": (0, 255, 255),
            "bad": (0, 0, 255),
        }.get(quality, (128, 128, 128))
        put_line(f"Quality: {quality}", quality_color, 4)

        breathing_color = (0, 255, 0) if breathing else (0, 0, 255)
        put_line(f"Breathing: {'YES' if breathing else 'NO'}", breathing_color, 5)

        # ── Warning banner ──
        if pause >= 30:
            self._draw_warning_banner(display, "CRITICAL: PAUSE >= 30s", (0, 0, 200))
        elif pause >= 20:
            self._draw_warning_banner(display, "APNEA: PAUSE >= 20s", (0, 80, 255))
        elif pause >= 10:
            self._draw_warning_banner(display, "WARNING: PAUSE >= 10s", (0, 200, 255))

        return display

    def _draw_warning_banner(self, frame, text, bg_color):
        """Draw a warning banner at the bottom of the frame."""
        h, w = frame.shape[:2]
        banner_h = 40
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, h - banner_h), (w, h), bg_color, -1)
        cv2.addWeighted(overlay, 0.7, frame, 0.3, 0, frame)
        cv2.putText(frame, text, (w // 2 - 150, h - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)

    # ─── Color Calibration Mode ─────────────────────────────────

    def run_color_calibration(self):
        """
        Interactive mode that shows the HSV mask for the selected color.
        Useful for tuning marker detection in your specific lighting.
        Press 'q' to exit.
        """
        self._open_camera()
        print(f"\n[COLOR CALIBRATION] Showing HSV mask for '{self.marker_color}'")
        print("Press 'q' to exit.\n")

        try:
            while True:
                frame = self._read_frame()
                if frame is None:
                    continue

                # Convert to HSV using the correct color space
                if self.frame_format == "RGB":
                    hsv = cv2.cvtColor(frame, cv2.COLOR_RGB2HSV)
                else:
                    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

                ranges = MARKER_HSV_RANGES[self.marker_color]
                mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
                for r in ranges:
                    mask |= cv2.inRange(hsv, r["lower"], r["upper"])

                kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
                mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=2)
                mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)

                # Convert frame to BGR for display if needed
                if self.frame_format == "RGB":
                    display_frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                else:
                    display_frame = frame

                # Show original + mask side by side
                mask_colored = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)
                combined = np.hstack([display_frame, mask_colored])
                cv2.putText(combined, f"Color: {self.marker_color} | Press 'q' to exit",
                            (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
                cv2.imshow("Color Calibration", combined)

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        finally:
            self._close_camera()
            cv2.destroyAllWindows()

    # ─── Main Run Loop ──────────────────────────────────────────

    def run(self):
        """
        Main processing loop. Blocks until stopped.

        Call calibrate() before run().
        Call stop() from another thread or use Ctrl+C to exit.
        """
        if not self.calibrated:
            raise RuntimeError("Module not calibrated. Call calibrate() first.")

        self._running = True
        self._last_output_time = time.monotonic()
        self._total_frames = 0
        self._detected_frames = 0

        logger.info("Camera breathing module RUNNING. Press 'q' in window or Ctrl+C to stop.")
        print("[RUNNING] Camera breathing module active. Press 'q' to stop.\n")

        try:
            while self._running:
                frame_start = time.monotonic()
                frame = self._read_frame()
                if frame is None:
                    time.sleep(0.01)
                    continue

                self._total_frames += 1
                current_time = time.monotonic()

                # ── Detect marker ──
                marker_result = self._detect_marker(frame)

                if marker_result is not None:
                    x, y, r = marker_result
                    self._marker_visible = True
                    self._last_marker_seen_time = current_time
                    self._detected_frames += 1
                    self._frames_since_marker = 0

                    # Update breathing signal with new y position
                    self._update_breathing_signal(float(y), current_time)
                else:
                    self._marker_visible = False
                    self._frames_since_marker += 1

                # ── Calculate and output features every 1 second ──
                if current_time - self._last_output_time >= 1.0:
                    reading = self._calculate_features(current_time)

                    # Store latest reading (thread-safe)
                    with self._reading_lock:
                        self._latest_reading = reading

                    # Invoke callback
                    if self.on_reading_callback is not None:
                        try:
                            self.on_reading_callback(reading)
                        except Exception as e:
                            logger.error(f"Reading callback error: {e}")

                    self._last_output_time = current_time

                    # Reset frame counters for next interval
                    self._total_frames = 0
                    self._detected_frames = 0

                # ── Visualization ──
                if not self.headless:
                    reading = self._latest_reading or self._calculate_features(current_time)
                    display = self._draw_overlay(frame, marker_result, reading)
                    cv2.imshow("Camera Breathing Module", display)
                    key = cv2.waitKey(1) & 0xFF
                    if key == ord("q"):
                        logger.info("User pressed 'q' — stopping.")
                        break

                # ── Frame rate control ──
                elapsed = time.monotonic() - frame_start
                target_delay = 1.0 / TARGET_FPS
                if elapsed < target_delay:
                    time.sleep(target_delay - elapsed)

        except KeyboardInterrupt:
            logger.info("KeyboardInterrupt — stopping.")
        finally:
            self._running = False
            self._close_camera()
            if not self.headless:
                cv2.destroyAllWindows()
            logger.info("Camera breathing module stopped.")

    def stop(self):
        """Stop the run loop from another thread."""
        self._running = False

    def get_latest_reading(self):
        """
        Get the latest respiratory reading (thread-safe).

        Returns:
            dict with all respiratory features, or None if no reading yet.
        """
        with self._reading_lock:
            return self._latest_reading.copy() if self._latest_reading else None

    @property
    def is_running(self):
        return self._running
