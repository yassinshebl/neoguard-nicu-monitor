import React, { useState } from 'react';
import { Shield, ShieldAlert, ShieldOff, Play, Pause, Activity } from 'lucide-react';
import { disablePrevention, enablePrevention } from '../services/api';
import { PreventionStatus } from '../types';

interface PreventionPanelProps {
  status: PreventionStatus | undefined;
  onStateChanged: () => void;
}

const PreventionPanel: React.FC<PreventionPanelProps> = ({ status, onStateChanged }) => {
  const [isUpdating, setIsUpdating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!status) {
    return (
      <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-sm">
        <h3 className="font-bold text-slate-800 flex items-center gap-2 mb-2">
          <Shield className="text-slate-400" size={18} /> Apnea Prevention System
        </h3>
        <p className="text-xs text-slate-400 font-medium">Prevention status unavailable (device offline).</p>
      </div>
    );
  }

  const {
    prevention_state,
    vibration_active,
    session_remaining_sec,
    cooldown_remaining_sec,
    trigger_risk_level,
    trigger_probability
  } = status;

  const handleToggleState = async () => {
    setIsUpdating(true);
    setError(null);
    try {
      if (prevention_state === 'DISABLED') {
        await enablePrevention();
      } else {
        await disablePrevention();
      }
      onStateChanged();
    } catch (err: any) {
      setError(err.message || 'Failed to update prevention state.');
    } finally {
      setIsUpdating(false);
    }
  };

  const getStatusColor = () => {
    switch (prevention_state) {
      case 'PREVENTION_ACTIVE':
        return 'bg-amber-500 text-white border-amber-600';
      case 'EMERGENCY_STOPPED':
        return 'bg-rose-600 text-white border-rose-700';
      case 'COOLDOWN':
        return 'bg-blue-500 text-white border-blue-600';
      case 'DISABLED':
        return 'bg-slate-400 text-white border-slate-500';
      default:
        return 'bg-emerald-500 text-white border-emerald-600';
    }
  };

  return (
    <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-sm space-y-5">
      <div className="flex items-center justify-between">
        <h3 className="font-bold text-slate-800 flex items-center gap-2">
          <Shield className="text-blue-600" size={18} /> Prevention State Machine
        </h3>
        <button
          onClick={handleToggleState}
          disabled={isUpdating}
          className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all flex items-center gap-1.5 active:scale-95 disabled:opacity-50 ${
            prevention_state === 'DISABLED'
              ? 'bg-blue-50 text-blue-700 hover:bg-blue-100'
              : 'bg-rose-50 text-rose-700 hover:bg-rose-100'
          }`}
        >
          {prevention_state === 'DISABLED' ? <Play size={12} /> : <Pause size={12} />}
          {prevention_state === 'DISABLED' ? 'Enable' : 'Disable Override'}
        </button>
      </div>

      {error && (
        <div className="bg-rose-50 text-rose-600 p-3 rounded-xl text-xs font-medium border border-rose-100">
          {error}
        </div>
      )}

      {/* State Badge Display */}
      <div className="flex items-center justify-between bg-slate-50 p-4 rounded-2xl border border-slate-100">
        <div>
          <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest block mb-1">Current State</span>
          <div className="flex items-center gap-2">
            <span className={`px-2.5 py-1 rounded-full text-xs font-black uppercase tracking-wider ${getStatusColor()}`}>
              {prevention_state.replace('_', ' ')}
            </span>
            {vibration_active && (
              <span className="w-2.5 h-2.5 rounded-full bg-amber-500 animate-ping" title="Mattress Vibrator ON" />
            )}
          </div>
        </div>

        {/* Timers */}
        <div className="text-right">
          {prevention_state === 'PREVENTION_ACTIVE' && (
            <>
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest block">Cycle Remaining</span>
              <span className="text-lg font-black font-mono text-amber-600">{session_remaining_sec}s</span>
            </>
          )}
          {prevention_state === 'COOLDOWN' && (
            <>
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest block">Cooldown Remaining</span>
              <span className="text-lg font-black font-mono text-blue-600">{cooldown_remaining_sec}s</span>
            </>
          )}
          {prevention_state === 'IDLE' && (
            <span className="text-xs font-semibold text-emerald-600">Monitoring Active</span>
          )}
          {prevention_state === 'DISABLED' && (
            <span className="text-xs font-semibold text-slate-400">Override Active</span>
          )}
        </div>
      </div>

      {/* State Trigger Context */}
      {trigger_risk_level && (
        <div className="text-xs text-slate-500 bg-slate-50 p-3 rounded-xl border border-slate-100/50 space-y-1">
          <div className="flex justify-between font-medium">
            <span>Trigger Risk Level:</span>
            <span className="font-bold text-slate-700">{trigger_risk_level}</span>
          </div>
          {trigger_probability !== null && (
            <div className="flex justify-between font-medium">
              <span>Trigger Probability:</span>
              <span className="font-bold text-slate-700">{(trigger_probability * 100).toFixed(0)}%</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default PreventionPanel;
