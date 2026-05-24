
import React, { useState } from 'react';
import { UserRole } from '../types';
import { Activity, ShieldCheck, Stethoscope, User } from 'lucide-react';

interface LoginProps {
  onLogin: (role: UserRole, name: string) => void;
}

const Login: React.FC<LoginProps> = ({ onLogin }) => {
  const [selectedRole, setSelectedRole] = useState<UserRole>(UserRole.DOCTOR);
  const [name, setName] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (name.trim()) {
      onLogin(selectedRole, name);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="max-w-md w-full">
        {/* Branding */}
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-blue-600 rounded-2xl text-white shadow-xl shadow-blue-200 mb-4">
            <Activity size={32} />
          </div>
          <h1 className="text-3xl font-bold text-slate-800 tracking-tight">NeoGuard NICU</h1>
          <p className="text-slate-500 mt-2 font-medium">Critical Care Monitoring Portal</p>
        </div>

        {/* Login Card */}
        <div className="bg-white p-8 rounded-3xl shadow-xl shadow-slate-200 border border-slate-100">
          <div className="flex items-center gap-2 mb-6 text-emerald-600 bg-emerald-50 w-fit px-3 py-1 rounded-full border border-emerald-100">
            <ShieldCheck size={14} />
            <span className="text-[10px] font-bold uppercase tracking-wider">Secure Medical Access</span>
          </div>

          <form onSubmit={handleSubmit} className="space-y-6">
            <div>
              <label className="block text-xs font-bold text-slate-500 uppercase tracking-widest mb-2">Full Name</label>
              <input
                required
                type="text"
                placeholder="Dr. Jordan Smith"
                className="w-full px-4 py-3 rounded-xl border border-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500/20 bg-slate-50 transition-all"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-500 uppercase tracking-widest mb-3">System Role</label>
              <div className="grid grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => setSelectedRole(UserRole.DOCTOR)}
                  className={`flex flex-col items-center gap-2 p-4 rounded-xl border-2 transition-all ${
                    selectedRole === UserRole.DOCTOR
                      ? 'border-blue-600 bg-blue-50 text-blue-700'
                      : 'border-slate-100 hover:border-slate-200 text-slate-400'
                  }`}
                >
                  <Stethoscope size={24} />
                  <span className="text-xs font-bold">Doctor</span>
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedRole(UserRole.NURSE)}
                  className={`flex flex-col items-center gap-2 p-4 rounded-xl border-2 transition-all ${
                    selectedRole === UserRole.NURSE
                      ? 'border-blue-600 bg-blue-50 text-blue-700'
                      : 'border-slate-100 hover:border-slate-200 text-slate-400'
                  }`}
                >
                  <User size={24} />
                  <span className="text-xs font-bold">Nurse</span>
                </button>
              </div>
            </div>

            <button
              type="submit"
              className="w-full py-4 bg-slate-800 text-white rounded-xl font-bold flex items-center justify-center gap-2 hover:bg-slate-900 transition-all shadow-lg active:scale-[0.98]"
            >
              Authenticate & Sign In
            </button>
          </form>

          <p className="mt-8 text-center text-xs text-slate-400 leading-relaxed">
            By signing in, you agree to the HIPAA compliance protocols and patient data privacy regulations. All actions are logged.
          </p>
        </div>

        {/* Footer Support */}
        <div className="mt-8 text-center">
          <p className="text-xs text-slate-400">
            Internal IT Support: <span className="text-blue-500 font-bold hover:underline cursor-pointer">ext-4402</span>
          </p>
        </div>
      </div>
    </div>
  );
};

export default Login;
