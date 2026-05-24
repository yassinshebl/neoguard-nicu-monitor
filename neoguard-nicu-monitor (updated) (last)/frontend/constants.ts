
import { Baby, AlertStatus, AlertEvent } from './types';

export const INITIAL_BABIES: Baby[] = [
  {
    id: "B-2041",
    name: "Baby Smith",
    vibrationActivity: 5,
    heartRate: 142,
    spO2: 98,
    temperature: 36.8,
    respRate: 45,
    status: AlertStatus.STABLE,
    thresholds: { vibrationLimit: 20 },
    incubatorReadings: { temp: 34.2, humidity: 65, oxygen: 21.2 },
    sensors: { respiratory: true, heartRate: true, temperature: true },
    history: Array.from({ length: 20 }).map((_, i) => ({
      time: `${10 + i}:00`,
      heartRate: 140 + Math.random() * 10,
      spO2: 97 + Math.random() * 2,
      temp: 36.5 + Math.random() * 0.5
    }))
  },
  {
    id: "B-2042",
    name: "Baby Jones",
    vibrationActivity: 15,
    heartRate: 165,
    spO2: 92,
    temperature: 38.2,
    respRate: 62,
    status: AlertStatus.WARNING,
    thresholds: { vibrationLimit: 20 },
    incubatorReadings: { temp: 35.5, humidity: 72, oxygen: 35.4 },
    sensors: { respiratory: true, heartRate: true, temperature: true },
    history: Array.from({ length: 20 }).map((_, i) => ({
      time: `${10 + i}:00`,
      heartRate: 155 + Math.random() * 20,
      spO2: 90 + Math.random() * 5,
      temp: 37.5 + Math.random() * 1.0
    }))
  },
  {
    id: "B-2043",
    name: "Baby Doe",
    vibrationActivity: 42,
    heartRate: 105,
    spO2: 88,
    temperature: 36.2,
    respRate: 18,
    status: AlertStatus.EMERGENCY,
    thresholds: { vibrationLimit: 30 },
    incubatorReadings: { temp: 33.8, humidity: 58, oxygen: 40.0 },
    sensors: { respiratory: true, heartRate: true, temperature: false },
    history: Array.from({ length: 20 }).map((_, i) => ({
      time: `${10 + i}:00`,
      heartRate: 110 + Math.random() * 20,
      spO2: 85 + Math.random() * 10,
      temp: 36.0 + Math.random() * 0.5
    }))
  },
  {
    id: "B-2044",
    name: "Baby Garcia",
    vibrationActivity: 10,
    heartRate: 138,
    spO2: 99,
    temperature: 36.9,
    respRate: 42,
    status: AlertStatus.STABLE,
    thresholds: { vibrationLimit: 20 },
    incubatorReadings: { temp: 34.0, humidity: 62, oxygen: 21.0 },
    sensors: { respiratory: true, heartRate: true, temperature: true },
    history: Array.from({ length: 20 }).map((_, i) => ({
      time: `${10 + i}:00`,
      heartRate: 135 + Math.random() * 10,
      spO2: 98 + Math.random() * 2,
      temp: 36.7 + Math.random() * 0.4
    }))
  }
];

export const INITIAL_ALERTS: AlertEvent[] = [
  {
    id: "A1",
    patientId: "B-2043",
    type: "VIBRATION",
    message: "Extended vibration period detected (42s)",
    timestamp: new Date().toLocaleTimeString(),
    severity: AlertStatus.EMERGENCY
  }
];
