import React, { useState } from 'react';
import { ShieldAlert, AlertOctagon } from 'lucide-react';
import { acknowledgeEmergency } from '../services/api';

interface ConfirmedApneaBannerProps {
  preventionState: string;
  onAcknowledged: () => void;
}

const ConfirmedApneaBanner: React.FC<ConfirmedApneaBannerProps> = ({ preventionState, onAcknowledged }) => {
  const [isAcknowledging, setIsAcknowledging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (preventionState !== 'EMERGENCY_STOPPED') return null;

  const handleAcknowledge = async () => {
    setIsAcknowledging(true);
    setError(null);
    try {
      await acknowledgeEmergency();
      onAcknowledged();
    } catch (err: any) {
      setError(err.message || 'Failed to acknowledge emergency.');
    } finally {
      setIsAcknowledging(false);
    }
  };

  return (
    <div className="bg-rose-50 border-2 border-rose-500 rounded-3xl p-6 shadow-lg shadow-rose-100 flex flex-col md:flex-row items-center justify-between gap-6 animate-pulse">
      <div className="flex items-center gap-4 text-rose-700">
        <div className="w-12 h-12 bg-rose-100 text-rose-600 rounded-2xl flex items-center justify-center">
          <AlertOctagon size={28} className="animate-bounce" />
        </div>
        <div>
          <h2 className="text-lg font-black tracking-tight">CONFIRMED APNEA DETECTED</h2>
          <p className="text-xs font-semibold text-rose-600">
            Emergency stimulation cycle finished. Infant breathing was not validated. Caregiver intervention required IMMEDIATELY!
          </p>
          {error && <span className="text-[11px] font-bold text-rose-500 block mt-1">Error: {error}</span>}
        </div>
      </div>
      <button
        onClick={handleAcknowledge}
        disabled={isAcknowledging}
        className="w-full md:w-auto px-6 py-3 bg-rose-600 hover:bg-rose-700 active:scale-95 text-white font-black text-sm uppercase rounded-2xl shadow-md transition-all whitespace-nowrap disabled:opacity-50"
      >
        {isAcknowledging ? 'Clearing Alert...' : 'Acknowledge & Reset State'}
      </button>
    </div>
  );
};

export default ConfirmedApneaBanner;
