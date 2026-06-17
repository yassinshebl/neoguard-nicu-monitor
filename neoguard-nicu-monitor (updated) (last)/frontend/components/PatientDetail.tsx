
import React, { useState } from 'react';
import { Baby, UserRole, AlertStatus } from '../types';
import { ArrowLeft, Wind, Activity, Zap, Save, ShieldAlert, Thermometer, Droplets } from 'lucide-react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import VitalCard from './VitalCard';
import { runPredictions, fetchPatients } from '../services/api';
import ConfirmedApneaBanner from './ConfirmedApneaBanner';
import PreventionPanel from './PreventionPanel';
import ThermalPanel from './ThermalPanel';
import EventLog from './EventLog';
import SimulationPanel from './SimulationPanel';
import DetectionPanel from './DetectionPanel';
import HumidityPanel from './HumidityPanel';

interface PatientDetailProps {
  baby: Baby;
  role: UserRole;
  onBack: () => void;
  onUpdateBaby: (baby: Baby) => void;
}

const PatientDetail: React.FC<PatientDetailProps> = ({ baby, role, onBack, onUpdateBaby }) => {
  const isDoctor = role === UserRole.DOCTOR;

  const [isPredicting, setIsPredicting] = useState(false);
  const [predictionsError, setPredictionsError] = useState<string | null>(null);

  const refreshPatientData = async () => {
    try {
      const babiesList = await fetchPatients();
      const updatedBaby = babiesList.find(b => b.id === baby.id);
      if (updatedBaby) {
        onUpdateBaby(updatedBaby);
      }
    } catch (err) {
      console.warn('Failed to refresh patient data:', err);
    }
  };

  const handleRunPredictions = async () => {
    setIsPredicting(true);
    setPredictionsError(null);
    try {
      const res = await runPredictions(baby.id);
      if (res && res.apnea && res.sepsis) {
        onUpdateBaby({
          ...baby,
          ml: {
            apnea: res.apnea.success ? {
              prediction: res.apnea.prediction,
              probability: res.apnea.probability,
              status: res.apnea.status
            } : null,
            sepsis: res.sepsis.success ? {
              score: res.sepsis.physiological_deterioration_score,
              percentage: res.sepsis.physiological_deterioration_percentage,
              risk_level: res.sepsis.risk_level,
              recommendation: res.sepsis.clinical_recommendation,
              contributors: res.sepsis.main_contributors
            } : null
          }
        });
      }
    } catch (err: any) {
      setPredictionsError(err.message || 'Failed to execute prediction models.');
    } finally {
      setIsPredicting(false);
    }
  };

  const handleThresholdChange = (key: 'vibrationLimit', val: number) => {
    if (!isDoctor) return;
    onUpdateBaby({
      ...baby,
      thresholds: { ...baby.thresholds, [key]: val }
    });
  };

  return (
    <div className="space-y-6 animate-in slide-in-from-right-4 duration-500">
      {/* Header */}
      <div className="flex items-center justify-between">
        <button onClick={onBack} className="flex items-center gap-2 text-slate-500 font-bold hover:text-slate-800 transition-colors">
          <ArrowLeft size={18} /> Back to Dashboard
        </button>
      </div>

      {/* Confirmed Apnea Emergency Banner */}
      {baby.systemStatus?.prevention && (
        <ConfirmedApneaBanner
          preventionState={baby.systemStatus.prevention.prevention_state}
          onAcknowledged={refreshPatientData}
        />
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column: Neonatal Vitals */}
        <div className="lg:col-span-2 space-y-6">
          <div className="bg-white p-6 rounded-2xl shadow-sm border border-slate-200">
            <div className="flex items-center justify-between mb-6">
              <div>
                <h1 className="text-2xl font-bold text-slate-800">{baby.name}</h1>
                <p className="text-slate-500 text-sm">Patient ID: <span className="font-mono text-blue-600 font-bold">{baby.id}</span></p>
              </div>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <VitalCard label="Heart Rate" value={baby.heartRate} unit="bpm" color={(baby.heartRate != null && baby.heartRate > 160) ? 'text-rose-600' : 'text-slate-800'} />
              <VitalCard label="SpO2" value={baby.spO2} unit="%" color={(baby.spO2 != null && baby.spO2 < 92) ? 'text-rose-600' : 'text-slate-800'} />
              <VitalCard label="Vibration" value={baby.vibrationActivity} unit="sec" color={baby.vibrationActivity > baby.thresholds.vibrationLimit ? 'text-rose-600' : 'text-slate-800'} />
              <VitalCard label="Skin Temp" value={baby.temperature} unit="°C" />
            </div>
          </div>

          {/* Chart Section */}
          <div className="bg-white p-6 rounded-2xl shadow-sm border border-slate-200">
            <div className="flex items-center justify-between mb-6">
              <h3 className="font-bold text-slate-800 flex items-center gap-2">
                <Activity className="text-blue-500" size={18} /> Vital Trend History
              </h3>
            </div>
            <div className="h-72 w-full min-w-0 min-h-[0px]">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={baby.history.filter(h => h.heartRate != null || h.spO2 != null)}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                  <XAxis dataKey="time" hide />
                  <YAxis orientation="right" tick={{ fontSize: 10 }} axisLine={false} tickLine={false} />
                  <Tooltip
                    formatter={(value: any) => value != null ? Number(value).toFixed(1) : 'No Data'}
                    contentStyle={{ borderRadius: '12px', border: 'none', boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)' }}
                  />
                  <Line type="monotone" dataKey="heartRate" stroke="#3b82f6" strokeWidth={2} dot={false} connectNulls />
                  <Line type="monotone" dataKey="spO2" stroke="#10b981" strokeWidth={2} dot={false} connectNulls />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Sensor Diagnostics */}
          <div className="bg-white p-6 rounded-2xl shadow-sm border border-slate-200">
            <h3 className="font-bold text-slate-800 mb-4 flex items-center gap-2">
              <Zap className="text-amber-500" size={18} /> Vital Lead Diagnostics
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className={`p-4 rounded-xl border flex items-center gap-3 ${baby.sensors.respiratory ? 'bg-emerald-50 border-emerald-100' : 'bg-rose-50 border-rose-100'}`}>
                <Wind className={baby.sensors.respiratory ? 'text-emerald-600' : 'text-rose-600'} size={20} />
                <div>
                  <div className="text-xs font-bold text-slate-500 uppercase">Respirator Lead</div>
                  <div className="text-xs font-bold">{baby.sensors.respiratory ? 'ACTIVE' : 'FAIL'}</div>
                </div>
              </div>
              <div className={`p-4 rounded-xl border flex items-center gap-3 ${baby.sensors.heartRate ? 'bg-emerald-50 border-emerald-100' : 'bg-rose-50 border-rose-100'}`}>
                <Activity className={baby.sensors.heartRate ? 'text-emerald-600' : 'text-rose-600'} size={20} />
                <div>
                  <div className="text-xs font-bold text-slate-500 uppercase">ECG Sensor</div>
                  <div className="text-xs font-bold">{baby.sensors.heartRate ? 'ACTIVE' : 'FAIL'}</div>
                </div>
              </div>
            </div>
          </div>

          {/* System Events Log */}
          <EventLog patientId={baby.id} />
        </div>

        {/* Right Column: Incubator Environment & Thresholds */}
        <div className="space-y-6">
          {/* Predictive AI Diagnostics Panel */}
          <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-sm space-y-6">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-800 flex items-center gap-2">
                <ShieldAlert className="text-blue-600" size={18} /> Predictive AI
              </h3>
              <button
                onClick={handleRunPredictions}
                disabled={isPredicting}
                className="px-3 py-1.5 rounded-xl text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 active:scale-95 transition-all flex items-center gap-1.5 shadow disabled:opacity-50"
              >
                <Activity size={12} className={isPredicting ? "animate-pulse" : ""} />
                {isPredicting ? "Analyzing..." : "Run ML"}
              </button>
            </div>

            {predictionsError && (
              <div className="bg-rose-50 text-rose-600 p-3 rounded-xl text-xs font-medium border border-rose-100">
                {predictionsError}
              </div>
            )}

            {/* Apnea Card */}
            <div className="bg-slate-50 p-4 rounded-2xl border border-slate-100 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest">Apnea Risk</span>
                <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                  baby.ml?.apnea?.status === 'High Risk' ? 'bg-rose-100 text-rose-700' :
                  baby.ml?.apnea?.status === 'Medium Risk' ? 'bg-amber-100 text-amber-700' :
                  'bg-emerald-100 text-emerald-700'
                }`}>
                  {baby.ml?.apnea?.status || 'No Data'}
                </span>
              </div>
              <div className="flex items-baseline justify-between">
                <span className="text-sm font-bold text-slate-700 capitalize">
                  {baby.ml?.apnea ? (baby.ml.apnea.prediction === 'pre_apnea' ? 'Pre-Apnea' : 'Inter-Apnea Stable') : 'Not Scored'}
                </span>
                <span className="text-xs font-mono font-bold text-slate-500">
                  {baby.ml?.apnea ? `${(baby.ml.apnea.probability * 100).toFixed(0)}%` : '--'}
                </span>
              </div>
            </div>

            {/* Sepsis Deterioration Score Card */}
            <div className="bg-slate-50 p-4 rounded-2xl border border-slate-100 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest">Sepsis Deterioration</span>
                <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                  baby.ml?.sepsis?.risk_level === 'Critical' || baby.ml?.sepsis?.risk_level === 'High' ? 'bg-rose-100 text-rose-700' :
                  baby.ml?.sepsis?.risk_level === 'Moderate' ? 'bg-amber-100 text-amber-700' :
                  'bg-emerald-100 text-emerald-700'
                }`}>
                  {baby.ml?.sepsis?.risk_level ? `${baby.ml.sepsis.risk_level} Risk` : 'No Data'}
                </span>
              </div>
              
              <div className="space-y-1">
                <div className="flex justify-between text-xs font-bold text-slate-600">
                  <span>Deterioration Score</span>
                  <span>{baby.ml?.sepsis?.percentage != null ? `${baby.ml.sepsis.percentage.toFixed(0)}%` : '--'}</span>
                </div>
                {/* Visual Progress Bar */}
                <div className="w-full bg-slate-200 h-2 rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-all duration-500 ${
                      (baby.ml?.sepsis?.percentage || 0) > 75 ? 'bg-rose-500' :
                      (baby.ml?.sepsis?.percentage || 0) > 40 ? 'bg-amber-500' :
                      'bg-emerald-500'
                    }`}
                    style={{ width: `${baby.ml?.sepsis?.percentage || 0}%` }}
                  />
                </div>
              </div>

              {baby.ml?.sepsis?.recommendation && (
                <p className="text-[10px] text-slate-500 bg-white p-2 rounded-xl border border-slate-100 italic leading-relaxed">
                  {baby.ml.sepsis.recommendation}
                </p>
              )}

              {baby.ml?.sepsis?.contributors && baby.ml.sepsis.contributors.length > 0 && baby.ml.sepsis.contributors[0] !== "No abnormal physiological thresholds violated." && (
                <div className="space-y-1">
                  <span className="text-[9px] font-bold text-slate-400 uppercase tracking-wider block">Identified Violations</span>
                  <div className="flex flex-col gap-1">
                    {baby.ml.sepsis.contributors.map((c, i) => (
                      <span key={i} className="text-[9px] font-bold text-rose-600 bg-rose-50 px-2 py-0.5 rounded border border-rose-100/50 truncate">
                        • {c}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Apnea Prevention State Machine */}
          <PreventionPanel
            status={baby.systemStatus?.prevention}
            onStateChanged={refreshPatientData}
          />

          {/* Live Apnea Detection */}
          <DetectionPanel status={baby.systemStatus?.detection} />

          {/* Incubator Environment Panel */}
          <div className="bg-slate-900 text-white p-6 rounded-3xl shadow-xl space-y-6">
            <h3 className="font-bold flex items-center gap-2 text-cyan-400">
              <Wind size={18} /> Incubator Environment
            </h3>
            <div className="grid grid-cols-1 gap-4">
              <div className="bg-slate-800/50 p-4 rounded-2xl border border-slate-700/50 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 bg-orange-500/20 text-orange-400 rounded-xl flex items-center justify-center">
                    <Thermometer size={20} />
                  </div>
                  <div>
                    <div className="text-[10px] font-bold text-slate-400 uppercase tracking-widest">Internal Temp</div>
                    <div className="text-lg font-bold">
                      {baby.incubatorReadings.temp != null ? `${baby.incubatorReadings.temp}°C` : '--'}
                    </div>
                  </div>
                </div>
              </div>
              <div className="bg-slate-800/50 p-4 rounded-2xl border border-slate-700/50 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 bg-cyan-500/20 text-cyan-400 rounded-xl flex items-center justify-center">
                    <Droplets size={20} />
                  </div>
                  <div>
                    <div className="text-[10px] font-bold text-slate-400 uppercase tracking-widest">Humidity (RH)</div>
                    <div className="text-lg font-bold">
                      {baby.incubatorReadings.humidity != null ? `${baby.incubatorReadings.humidity}%` : '--'}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Thermal Control Panel */}
          <ThermalPanel status={baby.systemStatus?.thermal} />

          {/* Humidity Control Panel */}
          <HumidityPanel status={baby.systemStatus?.humidity} />

          <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-sm space-y-6">
            <h3 className="font-bold text-slate-800 flex items-center gap-2">
              <ShieldAlert className="text-blue-600" size={18} /> Alarm Thresholds
            </h3>
            
            <div>
              <div className="flex justify-between mb-2">
                <span className="text-xs font-bold text-slate-500 uppercase tracking-widest">Vibration limit</span>
                <span className="text-xs font-mono font-bold bg-slate-100 px-2 py-0.5 rounded text-blue-600">{baby.thresholds.vibrationLimit}s</span>
              </div>
              <input
                type="range"
                disabled={!isDoctor}
                min="5"
                max="45"
                value={baby.thresholds.vibrationLimit}
                onChange={(e) => handleThresholdChange('vibrationLimit', parseInt(e.target.value))}
                className="w-full h-1.5 bg-slate-100 rounded-lg appearance-none cursor-pointer accent-slate-800 disabled:opacity-50"
              />
              <p className="text-[10px] text-slate-400 mt-2 font-medium italic">* Renamed from Apnea monitoring period.</p>
            </div>

            {isDoctor && (
              <button className="w-full py-4 bg-blue-600 text-white rounded-2xl font-bold flex items-center justify-center gap-2 hover:bg-blue-700 transition-all shadow-lg active:scale-95">
                <Save size={18} /> Update Limits
              </button>
            )}
          </div>

          {/* Simulation Controls Panel */}
          <SimulationPanel onSimulationAction={refreshPatientData} />
        </div>
      </div>
    </div>
  );
};

export default PatientDetail;
