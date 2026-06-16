import React, { useState, useEffect } from 'react';
import { Calendar, Search, RefreshCw, AlertTriangle, AlertCircle, CheckCircle, Info } from 'lucide-react';
import { fetchEvents } from '../services/api';

interface EventLogProps {
  patientId: string;
}

interface SystemEvent {
  timestamp: string;
  patient_id: string;
  event_type: string;
  severity: string; // Normal, Warning, High, Critical
  message: string;
  details: Record<string, any>;
}

const SeverityBadge: React.FC<{ severity: string }> = ({ severity }) => {
  const sev = severity ? severity.toLowerCase() : '';
  switch (sev) {
    case 'critical':
      return <span className="flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-700 uppercase"><AlertCircle size={10}/> Critical</span>;
    case 'high':
      return <span className="flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-orange-100 text-orange-700 uppercase"><AlertTriangle size={10}/> High</span>;
    case 'warning':
      return <span className="flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-700 uppercase"><AlertTriangle size={10}/> Warning</span>;
    default:
      return <span className="flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-700 uppercase"><CheckCircle size={10}/> Normal</span>;
  }
};

const EventLog: React.FC<EventLogProps> = ({ patientId }) => {
  const [events, setEvents] = useState<SystemEvent[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [limit, setLimit] = useState(50);
  const [range, setRange] = useState('-24h');
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState('ALL');

  const loadEvents = async () => {
    setIsLoading(true);
    try {
      const data = await fetchEvents(limit, range);
      setEvents(data);
    } catch (error) {
      console.warn('Failed to load system events from database:', error);
      setEvents([]);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadEvents();
  }, [patientId, limit, range]);

  const filteredEvents = events.filter(evt => {
    const msg = evt.message || "";
    const type = evt.event_type || "";
    const sev = evt.severity || "";
    
    const matchesSearch = msg.toLowerCase().includes(search.toLowerCase()) || 
                          type.toLowerCase().includes(search.toLowerCase());
    const matchesSeverity = severityFilter === 'ALL' || sev.toUpperCase() === severityFilter.toUpperCase();
    return matchesSearch && matchesSeverity;
  });

  const formatTimestamp = (ts: string) => {
    try {
      const d = new Date(ts);
      return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) + ' ' + d.toLocaleDateString([], { month: 'short', day: 'numeric' });
    } catch {
      return ts;
    }
  };

  return (
    <div className="bg-white rounded-3xl border border-slate-200 shadow-sm overflow-hidden">
      {/* Header and Controls */}
      <div className="p-6 border-b border-slate-100 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="font-bold text-slate-800 flex items-center gap-2">
              <Calendar className="text-blue-500" size={18} /> System Event Timeline
            </h3>
            <p className="text-xs text-slate-400 font-medium">Logged changes, alerts, and feedback cycles</p>
          </div>
          <button
            onClick={loadEvents}
            disabled={isLoading}
            className="p-2 text-slate-500 hover:text-blue-600 hover:bg-slate-50 rounded-xl transition-all disabled:opacity-50"
            title="Refresh Log"
          >
            <RefreshCw size={16} className={isLoading ? 'animate-spin' : ''} />
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          {/* Search bar */}
          <div className="relative sm:col-span-2">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={14} />
            <input
              type="text"
              placeholder="Search descriptions..."
              className="w-full pl-9 pr-3 py-1.5 rounded-xl border border-slate-200 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500/20 bg-white"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          {/* Severity filter */}
          <select
            className="px-3 py-1.5 rounded-xl border border-slate-200 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500/20 bg-white"
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
          >
            <option value="ALL">All Severities</option>
            <option value="NORMAL">Normal</option>
            <option value="WARNING">Warning</option>
            <option value="HIGH">High</option>
            <option value="CRITICAL">Critical</option>
          </select>

          {/* Time range */}
          <select
            className="px-3 py-1.5 rounded-xl border border-slate-200 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500/20 bg-white"
            value={range}
            onChange={(e) => setRange(e.target.value)}
          >
            <option value="-1h">Last Hour</option>
            <option value="-6h">Last 6 Hours</option>
            <option value="-24h">Last 24 Hours</option>
            <option value="-7d">Last 7 Days</option>
          </select>
        </div>
      </div>

      {/* Events List/Table */}
      <div className="max-h-96 overflow-y-auto">
        {isLoading && events.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400 font-medium flex items-center justify-center gap-2">
            <RefreshCw size={14} className="animate-spin" /> Querying InfluxDB...
          </div>
        ) : filteredEvents.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400 font-medium">
            No system events matching filters or database unavailable.
          </div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-slate-50 text-[10px] font-bold text-slate-400 uppercase tracking-widest border-b border-slate-100">
                <th className="px-5 py-3">Timestamp</th>
                <th className="px-5 py-3">Event Type</th>
                <th className="px-5 py-3">Severity</th>
                <th className="px-5 py-3">Message</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50 text-xs">
              {filteredEvents.map((evt, idx) => (
                <tr key={idx} className="hover:bg-slate-50/50 transition-colors">
                  <td className="px-5 py-3 font-medium text-slate-400 whitespace-nowrap">
                    {formatTimestamp(evt.timestamp)}
                  </td>
                  <td className="px-5 py-3 font-mono font-bold text-slate-600">
                    {evt.event_type}
                  </td>
                  <td className="px-5 py-3">
                    <SeverityBadge severity={evt.severity} />
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    <div className="font-medium">{evt.message}</div>
                    {evt.details && Object.keys(evt.details).length > 0 && (
                      <div className="text-[10px] text-slate-400 font-mono mt-0.5">
                        {JSON.stringify(evt.details)}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};

export default EventLog;
