
import React from 'react';

interface VitalCardProps {
  label: string;
  value: string | number;
  unit: string;
  trend?: 'up' | 'down' | 'stable';
  color?: string;
}

const VitalCard: React.FC<VitalCardProps> = ({ label, value, unit, trend, color = 'text-slate-800' }) => {
  return (
    <div className="bg-white p-4 rounded-xl shadow-sm border border-slate-100 flex flex-col justify-between hover:shadow-md transition-shadow">
      <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">{label}</span>
      <div className="flex items-baseline gap-1 mt-2">
        <span className={`text-2xl font-bold ${color}`}>{value}</span>
        <span className="text-xs text-slate-400 font-medium">{unit}</span>
      </div>
      {trend && (
        <div className="mt-2 text-[10px] font-bold">
          {trend === 'up' && <span className="text-rose-500">▲ ASCENDING</span>}
          {trend === 'down' && <span className="text-blue-500">▼ DESCENDING</span>}
          {trend === 'stable' && <span className="text-emerald-500">● STABLE</span>}
        </div>
      )}
    </div>
  );
};

export default VitalCard;
