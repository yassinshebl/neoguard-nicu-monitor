import React from 'react';
import { Eye, ShieldAlert, AlertTriangle, CheckCircle, Info } from 'lucide-react';
import { ApneaDetectionStatus } from '../types';

interface DetectionPanelProps {
  status: ApneaDetectionStatus | undefined;
}

const DetectionPanel: React.FC<DetectionPanelProps> = ({ status }) => {
  if (!status || !status.detection_class || status.detection_class === 'no_data') {
    return (
      <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-sm">
        <h3 className="font-bold text-slate-800 flex items-center gap-2 mb-2">
          <Eye className="text-slate-400" size={18} /> Live Apnea Detection
        </h3>
        <span className="inline-block px-2.5 py-1 rounded-full text-xs font-black uppercase tracking-wider bg-slate-100 text-slate-400 border border-slate-200 mb-2">
          No Data
        </span>
        <p className="text-xs text-slate-400 font-medium">
          {status?.recommended_action || 'No detection data available yet.'}
        </p>
      </div>
    );
  }

  const {
    detection_class,
    severity,
    confirmed_apnea,
    critical_event,
    reasons,
    recommended_action,
    key_values,
    live_pause_sec,
    window_max_pause_sec,
    data_quality
  } = status;

  const getClassBadgeColor = () => {
    switch (detection_class) {
      case 'critical_event':
        return 'bg-red-600 text-white border-red-700 animate-pulse font-extrabold';
      case 'apnea_event':
        return 'bg-rose-500 text-white border-rose-600 font-bold';
      case 'warning_pause':
        return 'bg-amber-500 text-white border-amber-600';
      case 'cardiorespiratory_warning':
        return 'bg-orange-400 text-white border-orange-500';
      case 'no_apnea':
        return 'bg-emerald-500 text-white border-emerald-600';
      default:
        return 'bg-slate-400 text-white border-slate-500';
    }
  };

  const getPanelIcon = () => {
    if (critical_event) return <ShieldAlert className="text-red-600 animate-bounce" size={20} />;
    if (confirmed_apnea) return <AlertTriangle className="text-rose-500" size={20} />;
    if (detection_class === 'warning_pause' || detection_class === 'cardiorespiratory_warning') {
      return <AlertTriangle className="text-amber-500" size={20} />;
    }
    if (detection_class === 'no_apnea') return <CheckCircle className="text-emerald-500" size={20} />;
    return <Info className="text-slate-500" size={20} />;
  };

  return (
    <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-sm space-y-5">
      <div className="flex items-center justify-between">
        <h3 className="font-bold text-slate-800 flex items-center gap-2">
          <Eye className="text-blue-600" size={18} /> Live Apnea Detection (v3)
        </h3>
        <span className="text-[10px] font-bold text-slate-400 bg-slate-100 px-2 py-0.5 rounded border border-slate-200">
          Rule-Based
        </span>
      </div>

      {/* Class display */}
      <div className="flex flex-col gap-3 bg-slate-50 p-4 rounded-2xl border border-slate-100">
        <div className="flex items-center justify-between">
          <div>
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest block mb-1">Live Classification</span>
            <div className="flex items-center gap-2">
              <span className={`px-2.5 py-1 rounded-full text-xs font-black uppercase tracking-wider ${getClassBadgeColor()}`}>
                {detection_class.replace('_', ' ')}
              </span>
            </div>
          </div>
          <div className="text-right">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest block">Severity</span>
            <span className={`text-xs font-black uppercase tracking-wider ${
              severity === 'Critical' ? 'text-red-600' :
              severity === 'High' ? 'text-rose-600' :
              severity === 'Warning' ? 'text-amber-500' :
              'text-emerald-600'
            }`}>{severity}</span>
          </div>
        </div>

        {/* Respiration data missing label */}
        {data_quality?.respiration_data_missing && (
          <span className="inline-block px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wide bg-slate-200 text-slate-600 w-fit">
            Respiration data missing
          </span>
        )}

        {/* Reasons block */}
        {reasons && reasons.length > 0 && (
          <div className="border-t border-slate-200/60 pt-2.5 space-y-1">
            <span className="text-[9px] font-bold text-slate-400 uppercase tracking-wider block">Trigger Reasons</span>
            <div className="flex flex-col gap-1">
              {reasons.map((r, i) => (
                <span key={i} className="text-xs font-semibold text-slate-700 bg-white px-2 py-1 rounded border border-slate-200 flex items-center gap-1.5">
                  <span className="w-1 h-1 rounded-full bg-slate-400" />
                  {r}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Recommended Action */}
      {recommended_action && (
        <div className="text-xs text-slate-600 bg-blue-50/50 p-3.5 rounded-2xl border border-blue-100 flex items-start gap-2.5">
          <div className="mt-0.5">{getPanelIcon()}</div>
          <div className="space-y-0.5">
            <div className="font-bold text-slate-800">Recommended Action</div>
            <p className="leading-relaxed font-medium">{recommended_action}</p>
          </div>
        </div>
      )}

      {/* Key Values Grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 pt-2">
        <div className="bg-slate-50 p-3 rounded-2xl border border-slate-100">
          <div className="text-[9px] font-bold text-slate-400 uppercase tracking-wider">Live Pause</div>
          <div className="text-sm font-black text-slate-700 font-mono">
            {live_pause_sec != null ? `${live_pause_sec.toFixed(1)}s` : '--'}
          </div>
        </div>
        <div className="bg-slate-50 p-3 rounded-2xl border border-slate-100">
          <div className="text-[9px] font-bold text-slate-400 uppercase tracking-wider">Max Window Pause</div>
          <div className="text-sm font-black text-slate-700 font-mono">
            {window_max_pause_sec != null ? `${window_max_pause_sec.toFixed(1)}s` : '--'}
          </div>
        </div>
        <div className="bg-slate-50 p-3 rounded-2xl border border-slate-100">
          <div className="text-[9px] font-bold text-slate-400 uppercase tracking-wider">Min HR</div>
          <div className="text-sm font-black text-slate-700 font-mono">
            {key_values?.min_hr !== null && key_values?.min_hr !== undefined ? `${key_values.min_hr.toFixed(0)} bpm` : '--'}
          </div>
        </div>
        <div className="bg-slate-50 p-3 rounded-2xl border border-slate-100">
          <div className="text-[9px] font-bold text-slate-400 uppercase tracking-wider">Min SpO₂</div>
          <div className="text-sm font-black text-slate-700 font-mono">
            {key_values?.min_spo2 !== null && key_values?.min_spo2 !== undefined ? `${key_values.min_spo2.toFixed(0)}%` : '--'}
          </div>
        </div>
      </div>
    </div>
  );
};

export default DetectionPanel;
