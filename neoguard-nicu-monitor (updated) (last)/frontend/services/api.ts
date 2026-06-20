/**
 * API Service for NeoGuard NICU Monitor (Updated Version)
 * Handles communication with the Flask backend and InfluxDB
 */

import { Baby, AlertEvent } from '../types';

const API_BASE_URL = (import.meta as any).env?.VITE_API_BASE_URL || 'http://localhost:8000/api';

/**
 * Fetch all patients from the database
 * @returns Promise<Baby[]> Array of patients
 */
export async function fetchPatients(): Promise<Baby[]> {
    const response = await fetch(`${API_BASE_URL}/patients`);
    if (!response.ok) {
        throw new Error(`Failed to fetch patients: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Fetch alert history from the database
 * @returns Promise<AlertEvent[]> Array of alerts
 */
export async function fetchAlerts(): Promise<AlertEvent[]> {
    const response = await fetch(`${API_BASE_URL}/alerts`);
    if (!response.ok) {
        throw new Error(`Failed to fetch alerts: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Check if the API server and database are healthy
 * @returns Promise<boolean> True if healthy
 */
export async function checkApiHealth(): Promise<boolean> {
    try {
        const response = await fetch(`${API_BASE_URL}/health`);
        if (!response.ok) return false;
        const data = await response.json();
        return data.status === 'healthy';
    } catch {
        return false;
    }
}

/**
 * Fetch all data from the database with fallback support
 * @param fallbackBabies Fallback data if API fails
 * @param fallbackAlerts Fallback alerts if API fails
 * @returns Promise with patients and alerts, using fallback on error
 */
export async function fetchAllData(
    fallbackBabies: Baby[],
    fallbackAlerts: AlertEvent[]
): Promise<{ babies: Baby[]; alerts: AlertEvent[]; isFromDatabase: boolean }> {
    try {
        const [babies, alerts] = await Promise.all([
            fetchPatients(),
            fetchAlerts()
        ]);

        // If we got data from the database, use it
        if (babies.length > 0) {
            return { babies, alerts, isFromDatabase: true };
        }

        // If database is empty, use fallback
        return { babies: fallbackBabies, alerts: fallbackAlerts, isFromDatabase: false };
    } catch (error) {
        console.warn('Failed to fetch from database, using simulated data:', error);
        return { babies: fallbackBabies, alerts: fallbackAlerts, isFromDatabase: false };
    }
}

/**
 * Execute machine learning model scoring run for a patient.
 * @param patientId The patient ID (e.g. baby_001)
 */
export async function runPredictions(patientId: string): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/patients/${patientId}/predictions/run`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({
            models: ["apnea", "sepsis"],
            store_result: true
        })
    });
    if (!response.ok) {
        throw new Error(`Failed to run ML predictions: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Fetch the latest scored ML predictions for a patient from InfluxDB database.
 * @param patientId The patient ID
 */
export async function fetchLatestPredictions(patientId: string): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/patients/${patientId}/predictions/latest`);
    if (!response.ok) {
        throw new Error(`Failed to fetch latest ML predictions: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Acknowledge apnea prevention emergency stopped state
 */
export async function acknowledgeEmergency(): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/prevention/acknowledge`, {
        method: 'POST'
    });
    if (!response.ok) {
        throw new Error(`Failed to acknowledge emergency: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Disable prevention system
 */
export async function disablePrevention(): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/prevention/disable`, {
        method: 'POST'
    });
    if (!response.ok) {
        throw new Error(`Failed to disable prevention: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Enable prevention system
 */
export async function enablePrevention(): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/prevention/enable`, {
        method: 'POST'
    });
    if (!response.ok) {
        throw new Error(`Failed to enable prevention: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Fetch central active control systems status snapshot
 */
export async function fetchSystemStatus(): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/system/status`);
    if (!response.ok) {
        throw new Error(`Failed to fetch system status: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Fetch system transition event logs from InfluxDB
 */
export async function fetchEvents(limit = 50, startRange = '-24h'): Promise<any[]> {
    const response = await fetch(`${API_BASE_URL}/events?limit=${limit}&start_range=${startRange}`);
    if (!response.ok) {
        throw new Error(`Failed to fetch events: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Trigger simulated apnea override in the background control loop
 */
export async function triggerSimulatedApnea(): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/simulation/trigger-apnea`, {
        method: 'POST'
    });
    if (!response.ok) {
        throw new Error(`Failed to trigger simulated apnea: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Trigger simulated sepsis risk percentage override
 */
export async function triggerSimulatedSepsis(percentage: number): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/simulation/trigger-sepsis`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({ percentage })
    });
    if (!response.ok) {
        throw new Error(`Failed to trigger simulated sepsis: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Trigger simulated incubator temperature override
 */
export async function triggerSimulatedTemp(temp: number): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/simulation/trigger-temp`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({ temp })
    });
    if (!response.ok) {
        throw new Error(`Failed to trigger simulated temp: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Trigger simulated incubator relative humidity override
 */
export async function triggerSimulatedHumidity(humidity: number): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/simulation/trigger-humidity`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({ humidity })
    });
    if (!response.ok) {
        throw new Error(`Failed to trigger simulated humidity: ${response.statusText}`);
    }
    return response.json();
}

/**
 * Reset all active simulation overrides
 */
export async function resetSimulation(): Promise<any> {
    const response = await fetch(`${API_BASE_URL}/simulation/reset`, {
        method: 'POST'
    });
    if (!response.ok) {
        throw new Error(`Failed to reset simulation: ${response.statusText}`);
    }
    return response.json();
}

// ---------------------------------------------------------------------------
// Committee Demo Mode
// ---------------------------------------------------------------------------

export interface DemoContext {
    case_name: string;
    patient_id: string;
    source: string;
    timeline_id: string;
    expires_at: string;
    remaining_sec: number;
    target_models: string[];
}

export interface DemoStatus {
    enabled: boolean;
    active: boolean;
    context: DemoContext | null;
}

/**
 * Read whether demo mode is enabled and the active demo context (if any).
 * Not gated — returns { enabled: false } when demo mode is off.
 */
export async function fetchDemoStatus(): Promise<DemoStatus> {
    const response = await fetch(`${API_BASE_URL}/demo/status`);
    if (!response.ok) {
        throw new Error(`Failed to fetch demo status: ${response.statusText}`);
    }
    return response.json();
}

/** Shared POST helper for demo seed/reset endpoints with 403-aware errors. */
async function postDemo(path: string): Promise<any> {
    const response = await fetch(`${API_BASE_URL}${path}`, { method: 'POST' });
    if (!response.ok) {
        let detail = response.statusText;
        try {
            const body = await response.json();
            if (body && body.detail) detail = body.detail;
        } catch {
            /* ignore body parse errors */
        }
        if (response.status === 403) {
            throw new Error(`Demo mode is disabled (403): ${detail}`);
        }
        throw new Error(`Demo request failed: ${detail}`);
    }
    return response.json();
}

/** Seed an S1-style stable baseline demo (apnea + sepsis). */
export async function seedDemoStable(): Promise<any> {
    return postDemo('/demo/seed/stable');
}

/** Seed an S2-style apnea + SVS demo (apnea only). */
export async function seedDemoApnea(): Promise<any> {
    return postDemo('/demo/seed/apnea');
}

/** Seed an S3-style sepsis prediction demo (sepsis only). */
export async function seedDemoSepsis(): Promise<any> {
    return postDemo('/demo/seed/sepsis');
}

/** Clear the active demo context and return to live sensor mode. */
export async function resetDemo(): Promise<any> {
    return postDemo('/demo/reset');
}
