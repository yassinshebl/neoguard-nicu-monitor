import React, { useEffect, useState, useCallback } from 'react';
import { Presentation, RefreshCw, Activity, HeartPulse, ShieldAlert } from 'lucide-react';
import {
  fetchDemoStatus,
  seedDemoStable,
  seedDemoApnea,
  seedDemoSepsis,
  resetDemo,
  DemoStatus,
} from '../services/api';

interface DemoPanelProps {
  onDemoAction?: () => void;
}

const APNEA_TEXT =
  'Seeds a complete 7.5-minute demo timeline. The Raspberry Pi system loop will run the real apnea model automatically. SVS starts only if the normal prevention logic receives a Medium/High risk prediction.';
const SEPSIS_TEXT =
  'Seeds a complete 6-hour sepsis timeline. The system loop will run the real sepsis model automatically. No actuator should run for sepsis.';

const DemoPanel: React.FC<DemoPanelProps> = ({ onDemoAction }) => {
  const [status, setStatus] = useState<DemoStatus | null>(null);
  const [loading, setLoading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const refreshStatus = useCallback(async () => {
    try {
      const s = await fetchDemoStatus();
      setStatus(s);
    } catch (err: any) {
      // Status endpoint is not gated; a failure here just means the backend
      // is unreachable. Surface nothing intrusive.
      setStatus({ enabled: false, active: false, context: null });
    }
  }, []);

  useEffect(() => {
    refreshStatus();
    const id = setInterval(refreshStatus, 5000);
    return () => clearInterval(id);
  }, [refreshStatus]);

  const runAction = async (name: string, apiFn: () => Promise<any>) => {
    setLoading(name);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFn();
      setMessage(res?.message || `Done: ${name}`);
      await refreshStatus();
      onDemoAction?.();
    } catch (err: any) {
      setError(err.message || `Failed: ${name}`);
    } finally {
      setLoading(null);
    }
  };

  const enabled = status?.enabled ?? false;
  const ctx = status?.context ?? null;
  const busy = loading !== null;

  return (
    <div className="bg-indigo-50/60 border-2 border-dashed border-indigo-200 p-6 rounded-3xl space-y-5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-indigo-700">
          <Presentation size={18} className="text-indigo-500" />
          <h3 className="font-bold text-sm uppercase tracking-wider">Committee Demo Mode</h3>
        </div>
        <span
          className={`text-[10px] font-bold uppercase tracking-wider px-2 py-1 rounded-full ${
            status?.active
              ? 'bg-emerald-100 text-emerald-700'
              : 'bg-slate-100 text-slate-500'
          }`}
        >
          {status?.active ? 'Active' : 'Inactive'}
        </span>
      </div>

      <p className="text-[11px] text-indigo-700/80 font-medium">
        Demo mode seeds a full backdated telemetry timeline. The Pi system loop runs the
        real apnea/sepsis models on it automatically — model windows are NOT shortened and
        live sensors keep writing in the background.
      </p>

      {!enabled && (
        <div className="bg-amber-50 text-amber-700 p-3 rounded-xl text-xs font-semibold border border-amber-100">
          Demo mode is disabled. Set <code>ENABLE_SCENARIO_TESTING=true</code> or{' '}
          <code>DEMO_MODE_ENABLED=true</code> on the backend to enable it.
        </div>
      )}

      {message && (
        <div className="bg-emerald-50 text-emerald-700 p-3 rounded-xl text-xs font-semibold border border-emerald-100">
          {message}
        </div>
      )}
      {error && (
        <div className="bg-rose-50 text-rose-600 p-3 rounded-xl text-xs font-semibold border border-rose-100">
          {error}
        </div>
      )}

      {ctx && (
        <div className="bg-white p-3.5 rounded-2xl border border-indigo-100 text-xs space-y-1">
          <div className="flex justify-between">
            <span className="text-slate-500 font-semibold">Active case</span>
            <span className="font-mono font-bold text-indigo-600 uppercase">{ctx.case_name}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500 font-semibold">Timeline ID</span>
            <span className="font-mono text-[10px] text-slate-700 truncate max-w-[60%]" title={ctx.timeline_id}>
              {ctx.timeline_id}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500 font-semibold">Targets</span>
            <span className="font-mono text-slate-700">{ctx.target_models.join(', ')}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500 font-semibold">Expires in</span>
            <span className="font-mono font-bold text-slate-800">{ctx.remaining_sec}s</span>
          </div>
        </div>
      )}

      <div className="space-y-3">
        <button
          onClick={() => runAction('Stable Baseline', seedDemoStable)}
          disabled={!enabled || busy}
          className="w-full p-3 bg-white border border-indigo-100 rounded-2xl text-left active:scale-[0.99] transition-all disabled:opacity-50 hover:border-indigo-300"
        >
          <span className="flex items-center gap-2 text-xs font-bold text-slate-700">
            <Activity size={14} className="text-emerald-500" />
            {loading === 'Stable Baseline' ? 'Seeding…' : 'Stable Baseline Demo'}
          </span>
          <span className="block text-[10px] text-slate-400 mt-1">
            Seeds a stable baseline timeline (apnea + sepsis both advisory).
          </span>
        </button>

        <button
          onClick={() => runAction('Apnea + SVS', seedDemoApnea)}
          disabled={!enabled || busy}
          className="w-full p-3 bg-white border border-indigo-100 rounded-2xl text-left active:scale-[0.99] transition-all disabled:opacity-50 hover:border-indigo-300"
        >
          <span className="flex items-center gap-2 text-xs font-bold text-slate-700">
            <HeartPulse size={14} className="text-rose-500" />
            {loading === 'Apnea + SVS' ? 'Seeding…' : 'Apnea + SVS Demo'}
          </span>
          <span className="block text-[10px] text-slate-400 mt-1">{APNEA_TEXT}</span>
        </button>

        <button
          onClick={() => runAction('Sepsis Prediction', seedDemoSepsis)}
          disabled={!enabled || busy}
          className="w-full p-3 bg-white border border-indigo-100 rounded-2xl text-left active:scale-[0.99] transition-all disabled:opacity-50 hover:border-indigo-300"
        >
          <span className="flex items-center gap-2 text-xs font-bold text-slate-700">
            <ShieldAlert size={14} className="text-amber-500" />
            {loading === 'Sepsis Prediction' ? 'Seeding…' : 'Sepsis Prediction Demo'}
          </span>
          <span className="block text-[10px] text-slate-400 mt-1">{SEPSIS_TEXT}</span>
        </button>

        <button
          onClick={() => runAction('Reset Demo', resetDemo)}
          disabled={!enabled || busy}
          className="w-full py-3 border border-rose-200 hover:bg-rose-50 text-rose-600 font-bold text-xs uppercase tracking-wider rounded-2xl flex items-center justify-center gap-1.5 active:scale-95 transition-all disabled:opacity-50"
        >
          <RefreshCw size={14} className={loading === 'Reset Demo' ? 'animate-spin' : ''} />
          Reset Demo Mode
        </button>
      </div>
    </div>
  );
};

export default DemoPanel;
