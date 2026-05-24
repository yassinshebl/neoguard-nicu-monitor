
import React from 'react';
import { Baby, UserRole, AlertStatus } from '../types';
import { ArrowLeft, Wind, Activity, Zap, Save, ShieldAlert, Thermometer, Droplets } from 'lucide-react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import VitalCard from './VitalCard';

interface PatientDetailProps {
  baby: Baby;
  role: UserRole;
  onBack: () => void;
  onUpdateBaby: (baby: Baby) => void;
}

const PatientDetail: React.FC<PatientDetailProps> = ({ baby, role, onBack, onUpdateBaby }) => {
  const isDoctor = role === UserRole.DOCTOR;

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
              <VitalCard label="Heart Rate" value={baby.heartRate} unit="bpm" color={baby.heartRate > 160 ? 'text-rose-600' : 'text-slate-800'} />
              <VitalCard label="SpO2" value={baby.spO2} unit="%" color={baby.spO2 < 92 ? 'text-rose-600' : 'text-slate-800'} />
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
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={baby.history}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                  <XAxis dataKey="time" hide />
                  <YAxis orientation="right" tick={{ fontSize: 10 }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={{ borderRadius: '12px', border: 'none', boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)' }} />
                  <Line type="monotone" dataKey="heartRate" stroke="#3b82f6" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="spO2" stroke="#10b981" strokeWidth={2} dot={false} />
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
        </div>

        {/* Right Column: Incubator Environment & Thresholds */}
        <div className="space-y-6">
          {/* Incubator Environment Panel */}
          <div className="bg-slate-900 text-white p-6 rounded-3xl shadow-xl space-y-6">
            <h3 className="font-bold flex items-center gap-2 text-cyan-400">
              <Thermometer size={18} /> Incubator Environment
            </h3>
            <div className="grid grid-cols-1 gap-4">
              <div className="bg-slate-800/50 p-4 rounded-2xl border border-slate-700/50 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 bg-orange-500/20 text-orange-400 rounded-xl flex items-center justify-center">
                    <Thermometer size={20} />
                  </div>
                  <div>
                    <div className="text-[10px] font-bold text-slate-400 uppercase tracking-widest">Internal Temp</div>
                    <div className="text-lg font-bold">{baby.incubatorReadings.temp}°C</div>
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
                    <div className="text-lg font-bold">{baby.incubatorReadings.humidity}%</div>
                  </div>
                </div>
              </div>
              <div className="bg-slate-800/50 p-4 rounded-2xl border border-slate-700/50 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 bg-blue-500/20 text-blue-400 rounded-xl flex items-center justify-center">
                    <Wind size={20} />
                  </div>
                  <div>
                    <div className="text-[10px] font-bold text-slate-400 uppercase tracking-widest">Oxygen FiO2</div>
                    <div className="text-lg font-bold">{baby.incubatorReadings.oxygen}%</div>
                  </div>
                </div>
              </div>
            </div>
          </div>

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
        </div>
      </div>
    </div>
  );
};

export default PatientDetail;
