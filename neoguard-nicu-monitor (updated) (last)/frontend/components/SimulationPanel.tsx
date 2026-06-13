import React, { useState } from 'react';
import { Terminal, RefreshCw, AlertTriangle, Thermometer, Droplets, ShieldAlert } from 'lucide-react';
import {
  triggerSimulatedApnea,
  triggerSimulatedSepsis,
  triggerSimulatedTemp,
  triggerSimulatedHumidity,
  resetSimulation
} from '../services/api';

interface SimulationPanelProps {
  onSimulationAction: () => void;
}

const SimulationPanel: React.FC<SimulationPanelProps> = ({ onSimulationAction }) => {
  const [loading, setLoading] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // States for inputs
  const [sepsisPct, setSepsisPct] = useState(85);
  const [tempVal, setTempVal] = useState(39.5);
  const [humidityVal, setHumidityVal] = useState(85);

  const runAction = async (name: string, apiFn: () => Promise<any>) => {
    setLoading(name);
    setError(null);
    setSuccess(null);
    try {
      await apiFn();
      setSuccess(`Successfully triggered: ${name}`);
      onSimulationAction();
    } catch (err: any) {
      setError(err.message || `Failed to trigger: ${name}`);
    } finally {
      setLoading(null);
    }
  };

  return (
    <div className="bg-slate-50 border-2 border-dashed border-slate-200 p-6 rounded-3xl space-y-5">
      <div className="flex items-center gap-2 text-slate-700">
        <Terminal size={18} className="text-slate-500" />
        <h3 className="font-bold text-sm uppercase tracking-wider">Developer Simulation Controls</h3>
      </div>

      {success && (
        <div className="bg-emerald-50 text-emerald-700 p-3 rounded-xl text-xs font-semibold border border-emerald-100 animate-in fade-in duration-300">
          {success}
        </div>
      )}
      {error && (
        <div className="bg-rose-50 text-rose-600 p-3 rounded-xl text-xs font-semibold border border-rose-100">
          {error}
        </div>
      )}

      <div className="space-y-4">
        {/* Apnea */}
        <div className="flex items-center justify-between bg-white p-3 rounded-2xl border border-slate-100">
          <div className="flex flex-col">
            <span className="text-xs font-bold text-slate-700">Simulate Apnea Pause</span>
            <span className="text-[10px] text-slate-400">Triggers 30s respiratory flatline</span>
          </div>
          <button
            onClick={() => runAction('Apnea Pause', triggerSimulatedApnea)}
            disabled={loading !== null}
            className="px-3 py-1.5 bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold rounded-xl active:scale-95 transition-all disabled:opacity-50"
          >
            {loading === 'Apnea Pause' ? 'Triggering...' : 'Flatline'}
          </button>
        </div>

        {/* Sepsis */}
        <div className="bg-white p-3.5 rounded-2xl border border-slate-100 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-slate-700">Simulate Sepsis Score</span>
            <span className="text-xs font-mono font-bold text-blue-600 bg-blue-50 px-2 py-0.5 rounded">{sepsisPct}%</span>
          </div>
          <div className="flex gap-3 items-center">
            <input
              type="range"
              min="0"
              max="100"
              value={sepsisPct}
              onChange={(e) => setSepsisPct(parseInt(e.target.value))}
              className="flex-1 h-1.5 bg-slate-100 rounded-lg appearance-none cursor-pointer accent-slate-800"
            />
            <button
              onClick={() => runAction(`Sepsis ${sepsisPct}%`, () => triggerSimulatedSepsis(sepsisPct))}
              disabled={loading !== null}
              className="px-3 py-1.5 bg-slate-800 hover:bg-slate-900 text-white text-xs font-bold rounded-xl active:scale-95 transition-all disabled:opacity-50"
            >
              Apply
            </button>
          </div>
        </div>

        {/* Temp Override */}
        <div className="bg-white p-3.5 rounded-2xl border border-slate-100 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-slate-700 flex items-center gap-1">
              <Thermometer size={14} className="text-orange-500" /> Incubator Temperature
            </span>
            <span className="text-xs font-mono font-bold text-orange-600 bg-orange-50 px-2 py-0.5 rounded">{tempVal}°C</span>
          </div>
          <div className="flex gap-3 items-center">
            <input
              type="range"
              min="30"
              max="43"
              step="0.1"
              value={tempVal}
              onChange={(e) => setTempVal(parseFloat(e.target.value))}
              className="flex-1 h-1.5 bg-slate-100 rounded-lg appearance-none cursor-pointer accent-slate-800"
            />
            <button
              onClick={() => runAction(`Temp ${tempVal}°C`, () => triggerSimulatedTemp(tempVal))}
              disabled={loading !== null}
              className="px-3 py-1.5 bg-slate-800 hover:bg-slate-900 text-white text-xs font-bold rounded-xl active:scale-95 transition-all disabled:opacity-50"
            >
              Apply
            </button>
          </div>
        </div>

        {/* Humidity Override */}
        <div className="bg-white p-3.5 rounded-2xl border border-slate-100 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-slate-700 flex items-center gap-1">
              <Droplets size={14} className="text-cyan-500" /> Relative Humidity
            </span>
            <span className="text-xs font-mono font-bold text-cyan-600 bg-cyan-50 px-2 py-0.5 rounded">{humidityVal}%</span>
          </div>
          <div className="flex gap-3 items-center">
            <input
              type="range"
              min="20"
              max="100"
              value={humidityVal}
              onChange={(e) => setHumidityVal(parseInt(e.target.value))}
              className="flex-1 h-1.5 bg-slate-100 rounded-lg appearance-none cursor-pointer accent-slate-800"
            />
            <button
              onClick={() => runAction(`Humidity ${humidityVal}%`, () => triggerSimulatedHumidity(humidityVal))}
              disabled={loading !== null}
              className="px-3 py-1.5 bg-slate-800 hover:bg-slate-900 text-white text-xs font-bold rounded-xl active:scale-95 transition-all disabled:opacity-50"
            >
              Apply
            </button>
          </div>
        </div>

        {/* Reset */}
        <button
          onClick={() => runAction('Reset Overrides', resetSimulation)}
          disabled={loading !== null}
          className="w-full py-3 border border-rose-200 hover:bg-rose-50 text-rose-600 font-bold text-xs uppercase tracking-wider rounded-2xl flex items-center justify-center gap-1.5 active:scale-95 transition-all disabled:opacity-50"
        >
          <RefreshCw size={14} className={loading === 'Reset Overrides' ? 'animate-spin' : ''} />
          Reset All Simulation Overrides
        </button>
      </div>
    </div>
  );
};

export default SimulationPanel;
