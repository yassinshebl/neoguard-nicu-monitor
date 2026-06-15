import React from 'react';
import { Droplets, CloudRain, AlertCircle } from 'lucide-react';
import { HumidityStatus } from '../types';

interface HumidityPanelProps {
  status: HumidityStatus | undefined;
}

const HumidityPanel: React.FC<HumidityPanelProps> = ({ status }) => {
  if (!status || !status.humidity_status) {
    return (
      <div className="bg-slate-900 text-white p-6 rounded-3xl shadow-xl space-y-6">
        <h3 className="font-bold flex items-center gap-2 text-cyan-400">
          <Droplets size={18} /> Humidity Control Status
        </h3>
        <p className="text-xs text-slate-400 font-medium">Humidity status unavailable (device offline).</p>
      </div>
    );
  }

  const {
    humidity_pct,
    humidity_status,
    alarm_active,
    humidifier_active,
    recommended_action
  } = status;

  return (
    <div className="bg-slate-900 text-white p-6 rounded-3xl shadow-xl space-y-6">
      <div className="flex items-center justify-between">
        <h3 className="font-bold flex items-center gap-2 text-cyan-400">
          <Droplets size={18} /> Humidity Control Status
        </h3>
        <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase tracking-wider ${
          humidity_status && humidity_status.toLowerCase().includes('warning') ? 'bg-rose-500 text-white animate-pulse' :
          'bg-emerald-500 text-white'
        }`}>
          {humidity_status ? humidity_status.replace('_', ' ') : 'UNKNOWN'}
        </span>
      </div>

      {/* Safety Alarm Status */}
      {alarm_active && (
        <div className="bg-rose-950/80 border border-rose-500 text-rose-300 p-3 rounded-2xl flex items-start gap-2.5 animate-pulse">
          <AlertCircle className="text-rose-400 shrink-0 mt-0.5" size={16} />
          <div>
            <div className="text-xs font-black uppercase tracking-wider">Humidity Warning Active</div>
            <div className="text-[10px] opacity-90 leading-tight">
              Incubator humidity has crossed configured safety boundaries!
            </div>
          </div>
        </div>
      )}

      {/* Actuator Status */}
      <div className="grid grid-cols-1 gap-4">
        {/* Humidifier Actuator */}
        <div className={`p-4 rounded-2xl border transition-all duration-300 ${
          humidifier_active 
            ? 'bg-cyan-500/20 border-cyan-500 text-cyan-200' 
            : 'bg-slate-800/40 border-slate-800 text-slate-400'
        }`}>
          <div className="flex items-center justify-between mb-2">
            <CloudRain size={20} className={humidifier_active ? 'text-cyan-400 animate-pulse' : 'text-slate-500'} />
            <span className="text-[9px] font-bold uppercase tracking-wider">Humidifier Actuator</span>
          </div>
          <span className="text-xs font-black">{humidifier_active ? 'HUMIDIFYING (ON)' : 'STANDBY (OFF)'}</span>
        </div>
      </div>

      {/* Recommended Actions */}
      {recommended_action && (
        <div className="text-[10.5px] text-slate-300 bg-slate-800/30 p-3.5 rounded-2xl border border-slate-800 italic leading-relaxed">
          <span className="font-bold uppercase not-italic text-slate-400 block mb-0.5 text-[9px] tracking-wider">Action Recommendation</span>
          {recommended_action}
        </div>
      )}
    </div>
  );
};

export default HumidityPanel;
