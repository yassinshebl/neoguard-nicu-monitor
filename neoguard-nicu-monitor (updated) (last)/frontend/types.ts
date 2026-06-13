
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
}

export interface PreventionStatus {
  prevention_state: string;
  vibration_active: boolean;
  session_remaining_sec: number;
  cooldown_remaining_sec: number;
  trigger_risk_level: string | null;
  trigger_probability: number | null;
}

export interface ThermalStatus {
  temperature_c: number | null;
  temperature_status: string;
  heater_active: boolean;
  fan_active: boolean;
  post_run_active: boolean;
  post_run_remaining_sec: number;
  alarm_active: boolean;
  buzzer_active: boolean;
  recommended_action: string;
}

export interface HumidityStatus {
  humidity_pct: number | null;
  humidity_status: string;
  alarm_active: boolean;
  recommended_action: string;
}

export interface SystemStatus {
  prevention: PreventionStatus;
  thermal: ThermalStatus;
  humidity: HumidityStatus;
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
  systemStatus?: SystemStatus;
}

export interface AlertEvent {
  id: string;
  patientId: string;
  type: 'VIBRATION' | 'VITALS' | 'HARDWARE' | 'ENVIRONMENT';
  message: string;
  timestamp: string;
  severity: AlertStatus;
}
