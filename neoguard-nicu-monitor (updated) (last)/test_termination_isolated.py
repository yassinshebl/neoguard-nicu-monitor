import time
import os
import sys
import subprocess
import tempfile
import math
import wave
import struct

# Waveform generator (from termination_actuator_controller.py)
def generate_termination_wav(path, freq_hz, amplitude, duration_sec, sample_rate=48000, ramp_ms=100.0):
    n_samples = max(1, int(sample_rate * duration_sec))
    ramp_samples = int(sample_rate * (max(ramp_ms, 0.0) / 1000.0))
    ramp_samples = min(ramp_samples, n_samples // 2)

    scale = amplitude * 32767.0
    frames = bytearray()

    for i in range(n_samples):
        t = i / sample_rate
        value = math.sin(2 * math.pi * freq_hz * t)

        if ramp_samples > 0:
            if i < ramp_samples:
                env = i / ramp_samples
            elif i >= n_samples - ramp_samples:
                env = (n_samples - 1 - i) / ramp_samples
            else:
                env = 1.0
        else:
            env = 1.0

        sample = value * env * scale
        sample = max(-32768.0, min(32767.0, sample))
        frames += struct.pack("<h", int(sample))

    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))

def main():
    device = sys.argv[1] if len(sys.argv) > 1 else "plughw:2,0"
    print(f"Using ALSA device: {device}")
    
    try:
        import RPi.GPIO as GPIO
    except ImportError:
        print("Error: RPi.GPIO not installed.")
        sys.exit(1)

    GPIO.setmode(GPIO.BCM)
    
    # Configure pins
    svs_pin = 22       # BCM 22 / Pin 15
    term_pin = 25      # BCM 25 / Pin 22
    
    print(f"Setting SVS Enable (BCM {svs_pin} / Pin 15) -> LOW (Disabled)")
    GPIO.setup(svs_pin, GPIO.OUT)
    GPIO.output(svs_pin, GPIO.LOW)
    
    print(f"Setting Termination Enable (BCM {term_pin} / Pin 22) -> HIGH (Enabled)")
    GPIO.setup(term_pin, GPIO.OUT)
    GPIO.output(term_pin, GPIO.HIGH)
    
    # Generate WAV
    fd, wav_path = tempfile.mkstemp(prefix="term_test_", suffix=".wav")
    os.close(fd)
    try:
        print("Generating 250Hz sine wave...")
        generate_termination_wav(wav_path, freq_hz=250.0, amplitude=0.18, duration_sec=4.0)
        
        cmd = ["aplay", "-q", "-D", device, wav_path]
        print(f"Running command: {' '.join(cmd)}")
        print("Playing audio (4 seconds)...")
        subprocess.run(cmd)
    finally:
        # Reset pins
        print("Resetting GPIO pins to LOW...")
        GPIO.output(svs_pin, GPIO.LOW)
        GPIO.output(term_pin, GPIO.LOW)
        GPIO.cleanup()
        
        if os.path.exists(wav_path):
            os.remove(wav_path)
            
    print("Test finished.")

if __name__ == "__main__":
    main()
