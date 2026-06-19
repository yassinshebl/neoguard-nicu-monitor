
export enum AlertStatus {
  STABLE = 'STABLE',
  WARNING = 'WARNING',
  EMERGENCY = 'EMERGENCY',
  NO_DATA = 'NO_DATA'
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
  svs_active: boolean;
  rescue_active: boolean;
  // termination_active is the same signal as rescue_active, exposed under
  // its current name (SVS = prevention, termination = confirmed apnea).
  // They are never true at the same time.
  termination_active: boolean;
  svs_remaining_sec: number;
  cooldown_remaining_sec: number;
  rescue_remaining_sec: number;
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
  humidifier_active: boolean;
  recommended_action: string;
}

export interface ApneaDetectionStatus {
  detection_class: string;
  severity: string;
  confirmed_apnea: boolean;
  critical_event: boolean;
  rescue_action_requested: boolean;
  reasons: string[];
  recommended_action: string;
  key_values: {
    max_pause_sec: number;
    min_hr: number | null;
    min_spo2: number | null;
    [key: string]: any;
  };
  live_pause_sec?: number | null;
  window_max_pause_sec?: number | null;
  data_quality?: {
    has_heart_rate?: boolean;
    has_spo2?: boolean;
    has_respiration_rate?: boolean;
    respiration_data_missing?: boolean;
    pause_source?: string;
    [key: string]: any;
  };
}

export interface ActuatorState {
  vibrators: boolean;
  heater: boolean;
  fan: boolean;
  buzzer: boolean;
  humidifier: boolean;
  svs_active: boolean;
  rescue_active: boolean;
  termination_active: boolean;
  last_change_time: string | null;
}

export interface SystemStatus {
  prevention: PreventionStatus;
  thermal: ThermalStatus;
  humidity: HumidityStatus;
  detection?: ApneaDetectionStatus;
  actuators?: ActuatorState;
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
      timestamp?: string | null;
      data_status?: string | null;
      window_points?: number | null;
    } | null;
    sepsis?: {
      score: number;
      percentage: number;
      risk_level: string;
      recommendation?: string;
      contributors?: string[];
      timestamp?: string | null;
      data_status?: string | null;
      window_points?: number | null;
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
