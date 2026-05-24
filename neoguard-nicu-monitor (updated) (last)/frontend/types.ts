
export enum AlertStatus {
  STABLE = 'STABLE',
  WARNING = 'WARNING',
  EMERGENCY = 'EMERGENCY'
}

export enum UserRole {
  DOCTOR = 'DOCTOR',
  NURSE = 'NURSE'
}

export interface VitalHistory {
  time: string;
  heartRate: number;
  spO2: number;
  temp: number;
}

export interface IncubatorEnvironment {
  temp: number;
  humidity: number;
  oxygen: number;
}

export interface Baby {
  id: string;
  name: string;
  vibrationActivity: number; // Formerly apneaRisk
  heartRate: number;
  spO2: number;
  temperature: number;
  respRate: number;
  status: AlertStatus;
  thresholds: {
    vibrationLimit: number; // Formerly apnea threshold
  };
  incubatorReadings: IncubatorEnvironment;
  sensors: {
    respiratory: boolean;
    heartRate: boolean;
    temperature: boolean;
  };
  history: VitalHistory[];
  ml?: {
    apnea?: {
      prediction: string;
      probability: number;
      status: string;
    } | null;
    sepsis?: {
      score: number;
      percentage: number;
      risk_level: string;
      recommendation?: string;
      contributors?: string[];
    } | null;
  } | null;
}

export interface AlertEvent {
  id: string;
  patientId: string;
  type: 'VIBRATION' | 'VITALS' | 'HARDWARE' | 'ENVIRONMENT';
  message: string;
  timestamp: string;
  severity: AlertStatus;
}
