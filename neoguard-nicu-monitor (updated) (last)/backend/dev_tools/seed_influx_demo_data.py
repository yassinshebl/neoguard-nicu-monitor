import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import argparse
import random
from datetime import datetime, timezone, timedelta
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
from backend import config

def seed_scenario(scenario: str, minutes: int):
    """
    Generate and write time-series points to InfluxDB for a target clinical scenario.
    """
    print(f"Seeding scenario '{scenario}' for the last {minutes} minutes...")
    
    client = InfluxDBClient(url=config.INFLUX_URL, token=config.INFLUX_TOKEN, org=config.INFLUX_ORG)
    write_api = client.write_api(write_options=SYNCHRONOUS)
    
    # 5-second sampling interval (matches real hardware script writes)
    sample_interval_sec = 5
    points_count = int((minutes * 60) / sample_interval_sec)
    
    now = datetime.now(timezone.utc)
    points = []
    
    # Clinical profiles
    for i in range(points_count):
        # Calculate sliding timestamps backwards in time
        time_offset = timedelta(seconds=(points_count - i) * sample_interval_sec)
        pt_time = now - time_offset
        
        # Initialize default stable physiological parameters
        hr = 145.0 + random.uniform(-4.0, 4.0)
        spo2 = 97.0 + random.uniform(-1.0, 1.0)
        rr = 45.0 + random.uniform(-3.0, 3.0)
        skin_temp = 36.7 + random.uniform(-0.2, 0.2)
        
        air_temp = 32.5 + random.uniform(-0.1, 0.1)
        humidity = 55.0 + random.uniform(-0.5, 0.5)
        
        # Scenario manipulations
        if scenario == "apnea":
            # Introduce a critical apnea event in the middle of the window
            # If we have 120 points (10 minutes), let's place it at points 80 to 90
            apnea_start = int(points_count * 0.65)
            apnea_end = int(points_count * 0.75)
            
            if apnea_start <= i <= apnea_end:
                # Breathing stops (pause)
                rr = 6.0 + random.uniform(-1.0, 1.0)
                # Severe desaturation
                spo2 = 82.0 + random.uniform(-2.0, 2.0)
                # Severe bradycardia HR drop
                hr = 78.0 + random.uniform(-3.0, 3.0)
            elif i > apnea_end:
                # Gradual recovery period
                recovery_pct = min(1.0, (i - apnea_end) / (points_count - apnea_end))
                rr = (6.0 * (1 - recovery_pct)) + (45.0 * recovery_pct) + random.uniform(-3, 3)
                spo2 = (82.0 * (1 - recovery_pct)) + (96.5 * recovery_pct) + random.uniform(-1, 1)
                hr = (78.0 * (1 - recovery_pct)) + (138.0 * recovery_pct) + random.uniform(-4, 4)
                
        elif scenario == "sepsis":
            # Simulate a 6-hour progressive deterioration (fever, tachycardia, tachypnea, HRV drop)
            progress = i / points_count
            
            # Fever drifts up from 36.8°C to 39.2°C
            skin_temp = 36.8 + (2.4 * progress) + random.uniform(-0.15, 0.15)
            # Tachycardia drifts up from 140 to 182 bpm
            hr = 140.0 + (42.0 * progress) + random.uniform(-2.0, 2.0) # Reduced standard deviation = HRV drop!
            # Tachypnea drifts up from 45 to 68 breaths/min
            rr = 45.0 + (23.0 * progress) + random.uniform(-2.0, 2.0)
            # SpO2 drifts down and becomes unstable
            spo2 = 97.0 - (4.5 * progress) + random.uniform(-1.5, 1.5)
            
        elif scenario == "missing_spo2":
            # Stable readings, but SpO2 is completely omitted
            spo2 = None
            
        # Build physiological vitals point
        vitals_point = Point("physiological_vitals").tag("patient_id", config.PATIENT_ID).tag("incubator_id", "incubator_01").time(pt_time)
        vitals_point = vitals_point.field("heart_rate", float(int(round(hr))))
        vitals_point = vitals_point.field("respiration_rate", float(int(round(rr))))
        vitals_point = vitals_point.field("skin_temp", float(skin_temp))
        if spo2 is not None:
            vitals_point = vitals_point.field("spo2", float(int(round(spo2))))
            
        # Build incubator environment point
        env_point = Point("incubator_environment").tag("incubator_id", "incubator_01").time(pt_time)
        env_point = env_point.field("air_temp", float(air_temp))
        env_point = env_point.field("humidity", float(humidity))
        
        points.extend([vitals_point, env_point])
        
    # Write batch to InfluxDB in chunks to avoid timeouts
    try:
        chunk_size = 500
        for i in range(0, len(points), chunk_size):
            chunk = points[i:i + chunk_size]
            write_api.write(bucket=config.INFLUX_BUCKET, org=config.INFLUX_ORG, record=chunk)
        print(f"Successfully seeded {len(points)} points into bucket '{config.INFLUX_BUCKET}'!")
    except Exception as e:
        print(f"Failed to write to InfluxDB. Error: {e}")
        
    client.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed NeoGuard InfluxDB with simulated clinical scenarios.")
    parser.add_argument("--scenario", choices=["stable", "apnea", "sepsis", "missing_spo2"], default="stable", help="Scenario to generate.")
    parser.add_argument("--minutes", type=int, default=10, help="Duration of history to seed in minutes.")
    
    args = parser.parse_args()
    
    # Adjust default seeding minutes for Sepsis (needs 6h/360m window to evaluate optimally)
    seeding_minutes = args.minutes
    if args.scenario == "sepsis" and args.minutes == 10:
        seeding_minutes = 360
        
    seed_scenario(args.scenario, seeding_minutes)
