import random

def generate_vitals():
    return {
        "heart_rate": random.randint(120, 160),
        "spo2": random.randint(90, 100),
        "respiration_rate": random.randint(30, 60),
        "skin_temp": round(random.uniform(36.5, 37.5), 1)
    }

def generate_environment():
    return {
        "air_temp": round(random.uniform(30, 34), 1),
        "humidity": float(random.randint(40, 70)),
        "oxygen_level": round(random.uniform(20, 22), 1)
    }