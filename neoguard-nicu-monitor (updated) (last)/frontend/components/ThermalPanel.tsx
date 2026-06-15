import React from 'react';
import { Thermometer, Fan, AlertTriangle, AlertCircle, RefreshCw } from 'lucide-react';
import { ThermalStatus } from '../types';

interface ThermalPanelProps {
  status: ThermalStatus | undefined;
}

const ThermalPanel: React.FC<ThermalPanelProps> = ({ status }) => {
  if (!status || !status.temperature_status) {
    return (
      <div className="bg-slate-900 text-white p-6 rounded-3xl shadow-xl space-y-6">
        <h3 className="font-bold flex items-center gap-2 text-cyan-400">
          <Thermometer size={18} /> Thermal Control Status
        </h3>
        <p className="text-xs text-slate-400 font-medium">Thermal status unavailable (device offline).</p>
      </div>
    );
  }

  const {
    temperature_c,
    temperature_status,
    heater_active,
    fan_active,
    post_run_active,
    post_run_remaining_sec,
    alarm_active,
    buzzer_active,
    recommended_action
  } = status;

  return (
    <div className="bg-slate-900 text-white p-6 rounded-3xl shadow-xl space-y-6">
      <div className="flex items-center justify-between">
        <h3 className="font-bold flex items-center gap-2 text-cyan-400">
          <Thermometer size={18} /> Thermal Control Status
        </h3>
        <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase tracking-wider ${
          temperature_status === 'CRITICAL_HIGH' || temperature_status === 'CRITICAL_LOW' ? 'bg-rose-500 text-white animate-pulse' :
          temperature_status === 'WARNING_HIGH' || temperature_status === 'WARNING_LOW' ? 'bg-amber-500 text-slate-900' :
          'bg-emerald-500 text-white'
        }`}>
          {temperature_status.replace('_', ' ')}
        </span>
      </div>

      {/* Safety Alarm/Buzzer Status */}
      {(alarm_active || buzzer_active) && (
        <div className="bg-rose-950/80 border border-rose-500 text-rose-300 p-3 rounded-2xl flex items-start gap-2.5 animate-pulse">
          <AlertCircle className="text-rose-400 shrink-0 mt-0.5" size={16} />
          <div>
            <div className="text-xs font-black uppercase tracking-wider">Safety Alarm Active</div>
            <div className="text-[10px] opacity-90 leading-tight">
              Incubator temperature exceeds safety boundaries! Physical buzzer is sounding.
            </div>
          </div>
        </div>
      )}

      {/* Actuator Statuses */}
      <div className="grid grid-cols-2 gap-4">
        {/* Heater */}
        <div className={`p-4 rounded-2xl border transition-all duration-300 ${
          heater_active 
            ? 'bg-orange-500/20 border-orange-500 text-orange-200' 
            : 'bg-slate-800/40 border-slate-800 text-slate-400'
        }`}>
          <div className="flex items-center justify-between mb-2">
            <Thermometer size={20} className={heater_active ? 'text-orange-400 animate-pulse' : 'text-slate-500'} />
            <span className="text-[9px] font-bold uppercase tracking-wider">Heater</span>
          </div>
          <span className="text-xs font-black">{heater_active ? 'HEATING' : 'STANDBY'}</span>
        </div>

        {/* Fan */}
        <div className={`p-4 rounded-2xl border transition-all duration-300 ${
          fan_active || post_run_active
            ? 'bg-cyan-500/20 border-cyan-500 text-cyan-200' 
            : 'bg-slate-800/40 border-slate-800 text-slate-400'
        }`}>
          <div className="flex items-center justify-between mb-2">
            <Fan size={20} className={`${fan_active || post_run_active ? 'text-cyan-400 animate-spin' : 'text-slate-500'}`} style={{ animationDuration: fan_active ? '1.5s' : '3s' }} />
            <span className="text-[9px] font-bold uppercase tracking-wider">Air Fan</span>
          </div>
          <span className="text-xs font-black">
            {fan_active ? 'EXTRACTING' : post_run_active ? 'COOLDOWN' : 'STANDBY'}
          </span>
        </div>
      </div>

      {/* Post-run Fan Details */}
      {post_run_active && (
        <div className="bg-slate-800/50 p-3.5 rounded-2xl border border-slate-700/50 flex items-center justify-between text-xs">
          <div className="flex items-center gap-2 text-cyan-400">
            <RefreshCw size={14} className="animate-spin" />
            <span className="font-semibold">Fan Cooldown:</span>
          </div>
          <span className="font-mono font-bold text-cyan-300">{post_run_remaining_sec}s remaining</span>
        </div>
      )}

      {/* recommended actions */}
      {recommended_action && (
        <div className="text-[10.5px] text-slate-300 bg-slate-800/30 p-3.5 rounded-2xl border border-slate-800 italic leading-relaxed">
          <span className="font-bold uppercase not-italic text-slate-400 block mb-0.5 text-[9px] tracking-wider">Action Recommendation</span>
          {recommended_action}
        </div>
      )}
    </div>
  );
};

export default ThermalPanel;
