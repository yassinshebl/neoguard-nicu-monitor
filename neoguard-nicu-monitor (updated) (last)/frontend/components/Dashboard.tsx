
import React, { useState } from 'react';
import { Baby, AlertEvent, AlertStatus } from '../types';
import { Search, Bell, AlertTriangle, ShieldAlert, CheckCircle, ArrowRight, Droplets, Wind, Thermometer } from 'lucide-react';

interface DashboardProps {
  babies: Baby[];
  alerts: AlertEvent[];
  onSelectBaby: (id: string) => void;
}

const StatusBadge: React.FC<{ status: AlertStatus }> = ({ status }) => {
  switch (status) {
    case AlertStatus.EMERGENCY:
      return <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-rose-100 text-rose-700 uppercase ring-1 ring-rose-200"><ShieldAlert size={12}/> Emergency</span>;
    case AlertStatus.WARNING:
      return <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-amber-100 text-amber-700 uppercase ring-1 ring-amber-200"><AlertTriangle size={12}/> Warning</span>;
    case AlertStatus.NO_DATA:
      return <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-slate-100 text-slate-500 uppercase ring-1 ring-slate-200">No Data</span>;
    default:
      return <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-emerald-100 text-emerald-700 uppercase ring-1 ring-emerald-200"><CheckCircle size={12}/> Stable</span>;
  }
};

const Dashboard: React.FC<DashboardProps> = ({ babies, alerts, onSelectBaby }) => {
  const [searchTerm, setSearchTerm] = useState('');

  const severityMap = {
    [AlertStatus.EMERGENCY]: 3,
    [AlertStatus.WARNING]: 2,
    [AlertStatus.STABLE]: 1,
    [AlertStatus.NO_DATA]: 0
  };

  const filteredBabies = babies.filter(b => 
    b.id.toLowerCase().includes(searchTerm.toLowerCase()) || 
    b.name.toLowerCase().includes(searchTerm.toLowerCase())
  );

  const sortedBabies = [...filteredBabies].sort((a, b) => {
    return (severityMap[b.status] || 0) - (severityMap[a.status] || 0);
  });

  return (
    <div className="space-y-8 animate-in fade-in duration-500">
      {/* Search & Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-800">NICU Overview</h1>
          <p className="text-slate-500">Monitoring {babies.length} active neonates</p>
        </div>
        <div className="relative w-full md:w-96">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={18} />
          <input
            type="text"
            placeholder="Search by ID or Name..."
            className="w-full pl-10 pr-4 py-2 rounded-xl border border-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500/20 bg-white"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
        </div>
      </div>

      {/* Patient Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {sortedBabies.map(baby => (
          <div key={baby.id} className="bg-white rounded-2xl shadow-sm border border-slate-200 overflow-hidden hover:border-blue-400 transition-all group">
            <div className="p-5 flex items-start justify-between border-b border-slate-50">
              <div className="flex items-center gap-4">
                <div className={`w-12 h-12 rounded-full flex items-center justify-center font-bold text-lg ${
                  baby.status === AlertStatus.EMERGENCY ? 'bg-rose-100 text-rose-600' :
                  baby.status === AlertStatus.WARNING ? 'bg-amber-100 text-amber-600' :
                  'bg-blue-100 text-blue-600'
                }`}>
                  {baby.id.slice(-2)}
                </div>
                <div>
                  <h3 className="font-bold text-slate-800">{baby.name}</h3>
                  <p className="text-xs text-slate-400 font-medium tracking-wide">ID: {baby.id}</p>
                </div>
              </div>
              <div className="flex flex-col items-end gap-1.5">
                <StatusBadge status={baby.status} />
                {baby.systemStatus?.prevention?.prevention_state && (
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider ${
                    baby.systemStatus.prevention.prevention_state === 'PREVENTION_ACTIVE' ? 'bg-amber-100 text-amber-800 ring-1 ring-amber-200 animate-pulse' :
                    baby.systemStatus.prevention.prevention_state === 'EMERGENCY_STOPPED' ? 'bg-rose-100 text-rose-800 ring-1 ring-rose-200 font-black' :
                    baby.systemStatus.prevention.prevention_state === 'DISABLED' ? 'bg-slate-100 text-slate-500' :
                    baby.systemStatus.prevention.prevention_state === 'COOLDOWN' ? 'bg-blue-100 text-blue-800' :
                    'bg-slate-100 text-slate-700'
                  }`}>
                    Prev: {baby.systemStatus.prevention.prevention_state.replace('_', ' ')}
                  </span>
                )}
              </div>
            </div>
            
            {/* Primary Vitals Row */}
            <div className="p-5 grid grid-cols-3 gap-4">
              <div>
                <span className="text-[10px] text-slate-400 font-bold uppercase block mb-1">Heart Rate</span>
                <span className={`text-lg font-bold ${
                  baby.heartRate != null && (baby.heartRate > 160 || baby.heartRate < 100)
                    ? 'text-rose-500' : 'text-slate-800'
                }`}>
                  {baby.heartRate ?? '--'} <small className="text-[10px] font-normal opacity-50">bpm</small>
                </span>
              </div>
              <div>
                <span className="text-[10px] text-slate-400 font-bold uppercase block mb-1">SpO2 (Neonatal)</span>
                <span className={`text-lg font-bold ${
                  baby.spO2 != null && baby.spO2 < 90 ? 'text-rose-500' : 'text-slate-800'
                }`}>
                  {baby.spO2 != null ? `${baby.spO2}%` : '--'}
                </span>
              </div>
              <div>
                <span className="text-[10px] text-slate-400 font-bold uppercase block mb-1">Vibration Period</span>
                <span className={`text-lg font-bold ${baby.vibrationActivity > baby.thresholds.vibrationLimit ? 'text-rose-500' : 'text-slate-800'}`}>
                  {baby.vibrationActivity}s
                </span>
              </div>
            </div>

            {/* Incubator Quick Reading Footer */}
            <div className="bg-slate-50/80 px-5 py-3 border-t border-slate-100 flex items-center justify-between">
              <div className="flex items-center gap-4">
                <div className="flex items-center gap-1.5 text-slate-500">
                  <Thermometer size={14} className="text-orange-500" />
                  <span className="text-[11px] font-bold">
                    {baby.incubatorReadings.temp != null ? `${baby.incubatorReadings.temp}°C` : '--'}
                  </span>
                </div>
                <div className="flex items-center gap-1.5 text-slate-500">
                  <Droplets size={14} className="text-cyan-500" />
                  <span className="text-[11px] font-bold">
                    {baby.incubatorReadings.humidity != null ? `${baby.incubatorReadings.humidity}% RH` : '--'}
                  </span>
                </div>
              </div>
              <button 
                onClick={() => onSelectBaby(baby.id)}
                className="text-blue-600 p-1 rounded-full hover:bg-blue-100 transition-colors"
              >
                <ArrowRight size={18} />
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Alert History */}
      <div className="bg-white rounded-2xl shadow-sm border border-slate-200 overflow-hidden">
        <div className="p-6 border-b border-slate-100 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Bell className="text-blue-500" size={20} />
            <h2 className="text-lg font-bold text-slate-800">Recent Alerts Log</h2>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="bg-slate-50 text-left">
                <th className="px-6 py-4 text-xs font-bold text-slate-500 uppercase tracking-wider">Timestamp</th>
                <th className="px-6 py-4 text-xs font-bold text-slate-500 uppercase tracking-wider">Patient ID</th>
                <th className="px-6 py-4 text-xs font-bold text-slate-500 uppercase tracking-wider">Severity</th>
                <th className="px-6 py-4 text-xs font-bold text-slate-500 uppercase tracking-wider">Description</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {alerts.map(alert => (
                <tr key={alert.id}>
                  <td className="px-6 py-4 text-sm text-slate-600">{alert.timestamp}</td>
                  <td className="px-6 py-4 text-sm text-blue-600 font-bold">{alert.patientId}</td>
                  <td className="px-6 py-4"><StatusBadge status={alert.severity} /></td>
                  <td className="px-6 py-4 text-sm text-slate-700">{alert.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
