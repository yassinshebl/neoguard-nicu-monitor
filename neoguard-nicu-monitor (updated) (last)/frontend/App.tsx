
import React, { useState, useEffect } from 'react';
import { Baby, AlertEvent, UserRole, AlertStatus } from './types';
import { INITIAL_BABIES, INITIAL_ALERTS } from './constants';
import Dashboard from './components/Dashboard';
import PatientDetail from './components/PatientDetail';
import Login from './components/Login';
import { User, Activity, LayoutDashboard, Stethoscope, AlertCircle, LogOut, Database, Wifi } from 'lucide-react';
import { fetchAllData } from './services/api';

const App: React.FC = () => {
  const [babies, setBabies] = useState<Baby[]>(INITIAL_BABIES);
  const [alerts, setAlerts] = useState<AlertEvent[]>(INITIAL_ALERTS);
  const [selectedPatientId, setSelectedPatientId] = useState<string | null>(null);

  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [userRole, setUserRole] = useState<UserRole>(UserRole.DOCTOR);
  const [userName, setUserName] = useState('');

  // Database connection state
  const [isFromDatabase, setIsFromDatabase] = useState(false);
  const [isLoading, setIsLoading] = useState(false);

  // Fetch data from database when authenticated
  useEffect(() => {
    if (!isAuthenticated) return;

    const loadData = async () => {
      setIsLoading(true);
      try {
        const { babies: dbBabies, alerts: dbAlerts, isFromDatabase: fromDb } = await fetchAllData(
          INITIAL_BABIES,
          INITIAL_ALERTS
        );
        setBabies(dbBabies);
        setAlerts(dbAlerts);
        setIsFromDatabase(fromDb);
        console.log(fromDb ? 'Loaded data from InfluxDB' : 'Using simulated data (database unavailable)');
      } catch (error) {
        console.error('Error loading data:', error);
        // Keep using simulated data on error
      } finally {
        setIsLoading(false);
      }
    };

    loadData();
  }, [isAuthenticated]);


  useEffect(() => {
    if (!isAuthenticated) return;
    if (isFromDatabase) return;

    const interval = setInterval(() => {
      setBabies(prevBabies => prevBabies.map(baby => {
        // Physical vitals simulation
        const hrChange = (Math.random() - 0.5) * 2;
        const spO2Change = (Math.random() - 0.5) * 0.5;
        const vibChange = (Math.random() - 0.5) * 4;

        const newHR = Math.round(Math.max(80, Math.min(200, baby.heartRate + hrChange)));
        const newSpO2 = Math.round(Math.max(85, Math.min(100, baby.spO2 + spO2Change)));
        const newVib = Math.max(0, Math.min(60, baby.vibrationActivity + vibChange));

        // Environment simulation (slow drift)
        const newEnvTemp = parseFloat((baby.incubatorReadings.temp + (Math.random() - 0.5) * 0.1).toFixed(1));
        const newEnvHum = Math.round(Math.max(30, Math.min(95, baby.incubatorReadings.humidity + (Math.random() - 0.5) * 2)));
        const newEnvO2 = parseFloat((baby.incubatorReadings.oxygen + (Math.random() - 0.5) * 0.2).toFixed(1));

        const newHistory = [...baby.history.slice(1), {
          time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          heartRate: newHR,
          spO2: newSpO2,
          temp: baby.temperature
        }];

        let status = AlertStatus.STABLE;
        if (newSpO2 < 90 || newHR < 100 || newVib > baby.thresholds.vibrationLimit) {
          status = AlertStatus.EMERGENCY;
        } else if (newSpO2 < 94) {
          status = AlertStatus.WARNING;
        }

        return {
          ...baby,
          heartRate: newHR,
          spO2: newSpO2,
          vibrationActivity: Math.round(newVib),
          incubatorReadings: {
            temp: newEnvTemp,
            humidity: newEnvHum,
            oxygen: Math.max(21, newEnvO2)
          },
          status,
          history: newHistory
        };
      }));
    }, 3000);

    return () => clearInterval(interval);
  }, [isAuthenticated]);

  const handleLogin = (role: UserRole, name: string) => {
    setUserRole(role);
    setUserName(name);
    setIsAuthenticated(true);
  };

  const handleLogout = () => {
    setIsAuthenticated(false);
    setSelectedPatientId(null);
  };

  const handleUpdateBaby = (updatedBaby: Baby) => {
    setBabies(prev => prev.map(b => b.id === updatedBaby.id ? updatedBaby : b));
  };

  const selectedBaby = babies.find(b => b.id === selectedPatientId);

  if (!isAuthenticated) {
    return <Login onLogin={handleLogin} />;
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col md:flex-row">
      {/* Sidebar Nav */}
      <aside className="w-full md:w-64 bg-white border-r border-slate-200 p-6 flex flex-col gap-8 md:sticky md:top-0 md:h-screen">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 bg-blue-600 rounded-xl flex items-center justify-center text-white shadow-lg shadow-blue-200">
            <Activity size={24} />
          </div>
          <span className="text-xl font-bold tracking-tight text-slate-800">NeoGuard</span>
        </div>

        <nav className="flex flex-col gap-2 flex-1">
          <button
            onClick={() => setSelectedPatientId(null)}
            className={`flex items-center gap-3 px-4 py-3 rounded-xl font-semibold transition-all ${!selectedPatientId ? 'bg-blue-50 text-blue-700' : 'text-slate-500 hover:bg-slate-50'}`}
          >
            <LayoutDashboard size={20} /> Dashboard
          </button>
          <div className="text-[10px] font-bold text-slate-400 uppercase tracking-widest px-4 mt-6 mb-2">My Patients</div>
          <div className="space-y-1">
            {babies.map(baby => (
              <button
                key={baby.id}
                onClick={() => setSelectedPatientId(baby.id)}
                className={`w-full flex items-center justify-between px-4 py-2.5 rounded-xl text-sm font-medium transition-all ${selectedPatientId === baby.id ? 'bg-blue-50 text-blue-700 font-bold' : 'text-slate-500 hover:bg-slate-50'}`}
              >
                {baby.id}
                {baby.status === AlertStatus.EMERGENCY && (
                  <div className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
                )}
              </button>
            ))}
          </div>
        </nav>

        {/* Database Connection Status */}
        <div className={`px-4 py-2 rounded-xl text-xs font-medium flex items-center gap-2 ${isFromDatabase ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'}`}>
          {isLoading ? (
            <>
              <Wifi size={14} className="animate-pulse" />
              Connecting...
            </>
          ) : isFromDatabase ? (
            <>
              <Database size={14} />
              Connected to InfluxDB
            </>
          ) : (
            <>
              <Wifi size={14} />
              Simulated Data Mode
            </>
          )}
        </div>

        {/* Logged in User Section */}
        <div className="mt-auto">
          <div className="bg-slate-50 p-4 rounded-2xl border border-slate-100 mb-2">
            <div className="flex items-center gap-3">
              <div className={`w-10 h-10 rounded-full flex items-center justify-center border-2 ${userRole === UserRole.DOCTOR ? 'border-blue-200 bg-blue-100 text-blue-600' : 'border-emerald-200 bg-emerald-100 text-emerald-600'}`}>
                {userRole === UserRole.DOCTOR ? <Stethoscope size={20} /> : <User size={20} />}
              </div>
              <div className="overflow-hidden">
                <div className="text-xs font-bold text-slate-800 truncate">{userName}</div>
                <div className={`text-[10px] font-bold uppercase tracking-wider ${userRole === UserRole.DOCTOR ? 'text-blue-500' : 'text-emerald-500'}`}>
                  {userRole}
                </div>
              </div>
            </div>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-2 py-3 text-xs font-bold text-rose-500 hover:bg-rose-50 rounded-xl transition-all"
          >
            <LogOut size={14} /> Log Out System
          </button>
        </div>
      </aside>

      <main className="flex-1 p-4 md:p-8 overflow-y-auto">
        {selectedPatientId && selectedBaby ? (
          <PatientDetail
            baby={selectedBaby}
            role={userRole}
            onBack={() => setSelectedPatientId(null)}
            onUpdateBaby={handleUpdateBaby}
          />
        ) : (
          <Dashboard
            babies={babies}
            alerts={alerts}
            onSelectBaby={setSelectedPatientId}
          />
        )}
      </main>

      {/* Sticky Quick Alert Bar */}
      {babies.some(b => b.status === AlertStatus.EMERGENCY) && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 bg-rose-600 text-white px-6 py-3 rounded-full shadow-2xl flex items-center gap-4 animate-bounce z-50 ring-4 ring-rose-500/20">
          <AlertCircle size={20} />
          <span className="font-bold text-sm truncate max-w-xs md:max-w-none">
            Action Required: Critical vitals detected!
          </span>
          <button
            onClick={() => {
              const problemBaby = babies.find(b => b.status === AlertStatus.EMERGENCY);
              if (problemBaby) setSelectedPatientId(problemBaby.id);
            }}
            className="bg-white text-rose-600 px-3 py-1 rounded-full text-xs font-black uppercase hover:bg-rose-50 transition-colors whitespace-nowrap"
          >
            Go to Event
          </button>
        </div>
      )}
    </div>
  );
};

export default App;
