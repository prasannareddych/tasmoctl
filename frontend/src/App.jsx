import React, { useState, useEffect, useRef } from 'react';
import { 
  Power, 
  Clock, 
  Calendar, 
  ListFilter, 
  Plus, 
  Trash2, 
  Edit3, 
  ExternalLink, 
  CheckCircle2, 
  AlertCircle, 
  RefreshCw, 
  Zap, 
  SlidersHorizontal,
  ChevronRight,
  X
} from 'lucide-react';

export default function App() {
  const [tab, setTab] = useState('devices'); // 'devices' | 'schedules' | 'logs'
  const [devices, setDevices] = useState([]);
  const [schedules, setSchedules] = useState([]);
  const [logs, setLogs] = useState([]);
  const [sseConnected, setSseConnected] = useState(false);
  const [toast, setToast] = useState(null);
  const [togglingMap, setTogglingMap] = useState({});

  // Modals
  const [deviceModal, setDeviceModal] = useState({ open: false, isEdit: false, id: null, form: { name: '', ip: '', port: 80 } });
  const [scheduleModal, setScheduleModal] = useState({
    open: false,
    isEdit: false,
    id: null,
    form: { device_id: '', label: '', start_time: '18:00', end_time: '23:00', start_action: 'ON', end_action: 'OFF', mode: 'set_and_forget', enabled: 1 }
  });

  const toastTimerRef = useRef(null);

  const showToast = (message, type = 'success') => {
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    setToast({ message, type });
    toastTimerRef.current = setTimeout(() => setToast(null), 3500);
  };

  const fetchDevices = async () => {
    try {
      const res = await fetch('/api/devices');
      if (res.ok) {
        const data = await res.json();
        setDevices(prev => {
          // Merge preserving existing live_state if available
          return data.map(item => {
            const existing = prev.find(p => p.id === item.id);
            return existing && existing.live_state ? { ...item, live_state: existing.live_state } : item;
          });
        });
      }
    } catch (e) {
      console.error(e);
    }
  };

  const fetchSchedules = async () => {
    try {
      const res = await fetch('/api/schedules');
      if (res.ok) setSchedules(await res.json());
    } catch (e) {
      console.error(e);
    }
  };

  const fetchLogs = async () => {
    try {
      const res = await fetch('/api/log?limit=100');
      if (res.ok) setLogs(await res.json());
    } catch (e) {
      console.error(e);
    }
  };

  useEffect(() => {
    fetchDevices();
    fetchSchedules();
    fetchLogs();

    // Setup SSE for real-time live state sync
    const evtSource = new EventSource('/api/stream');
    evtSource.onopen = () => setSseConnected(true);
    evtSource.onmessage = (event) => {
      try {
        const liveData = JSON.parse(event.data);
        if (Array.isArray(liveData)) {
          setDevices(prev => {
            return liveData.map(liveItem => {
              const matched = prev.find(p => p.id === liveItem.id);
              return matched ? { ...matched, live_state: liveItem.live_state, schedule_count: liveItem.schedule_count } : liveItem;
            });
          });
        }
      } catch (err) {
        console.error('SSE Error:', err);
      }
    };
    evtSource.onerror = () => setSseConnected(false);

    return () => evtSource.close();
  }, []);

  // Actions
  const handleToggle = async (dev) => {
    setTogglingMap(prev => ({ ...prev, [dev.id]: true }));
    try {
      const res = await fetch(`/api/devices/${dev.id}/toggle`, { method: 'POST' });
      const data = await res.json();
      if (data.status === 'OK') {
        setDevices(prev => prev.map(d => d.id === dev.id ? { ...d, live_state: data.state } : d));
        showToast(`${dev.name || dev.ip} switched to ${data.state}`, 'success');
        fetchLogs();
      } else {
        showToast(`Toggle failed: ${data.error || 'Device unreachable'}`, 'error');
      }
    } catch (err) {
      showToast(`Network error: ${err.message}`, 'error');
    } finally {
      setTogglingMap(prev => ({ ...prev, [dev.id]: false }));
    }
  };

  const saveDevice = async (e) => {
    e.preventDefault();
    const { isEdit, id, form } = deviceModal;
    if (!form.ip.trim()) return showToast('IP address is required', 'error');

    const method = isEdit ? 'PATCH' : 'POST';
    const url = isEdit ? `/api/devices/${id}` : '/api/devices';

    try {
      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(form)
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Save failed');
      }
      showToast(isEdit ? 'Device updated' : 'Device registered', 'success');
      setDeviceModal(prev => ({ ...prev, open: false }));
      await fetchDevices();
    } catch (err) {
      showToast(err.message, 'error');
    }
  };

  const deleteDevice = async (id) => {
    if (!confirm('Are you sure you want to remove this device and all its schedules?')) return;
    try {
      const res = await fetch(`/api/devices/${id}`, { method: 'DELETE' });
      if (res.ok) {
        showToast('Device removed', 'success');
        await fetchDevices();
        await fetchSchedules();
      }
    } catch (e) {
      showToast('Delete failed', 'error');
    }
  };

  const saveSchedule = async (e) => {
    e.preventDefault();
    const { isEdit, id, form } = scheduleModal;
    const method = isEdit ? 'PATCH' : 'POST';
    const url = isEdit ? `/api/schedules/${id}` : `/api/devices/${form.device_id}/schedules`;

    try {
      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(form)
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Save schedule failed');
      }
      showToast(isEdit ? 'Schedule updated' : 'Schedule created', 'success');
      setScheduleModal(prev => ({ ...prev, open: false }));
      await fetchSchedules();
      await fetchDevices();
    } catch (err) {
      showToast(err.message, 'error');
    }
  };

  const toggleScheduleEnabled = async (sched) => {
    const next = sched.enabled ? 0 : 1;
    try {
      const res = await fetch(`/api/schedules/${sched.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: next })
      });
      if (res.ok) {
        setSchedules(prev => prev.map(s => s.id === sched.id ? { ...s, enabled: next } : s));
        showToast(next ? 'Schedule enabled' : 'Schedule paused', 'success');
      }
    } catch (e) {
      showToast('Failed to update schedule', 'error');
    }
  };

  const deleteSchedule = async (id) => {
    if (!confirm('Delete this schedule?')) return;
    try {
      const res = await fetch(`/api/schedules/${id}`, { method: 'DELETE' });
      if (res.ok) {
        showToast('Schedule deleted', 'success');
        await fetchSchedules();
        await fetchDevices();
      }
    } catch (e) {
      showToast('Delete failed', 'error');
    }
  };

  return (
    <div className="flex flex-col min-h-screen bg-slate-950 text-slate-100 font-sans pb-24 md:pb-8">
      
      {/* ── Top Bar ────────────────────────────────────────────── */}
      <header className="sticky top-0 z-30 bg-slate-900/80 backdrop-blur-md border-b border-slate-800/80 px-4 py-3 sm:px-6">
        <div className="max-w-4xl mx-auto flex items-center justify-between">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-400 font-mono font-bold shadow-sm">
              <Zap className="w-4 h-4 fill-current" />
            </div>
            <div>
              <div className="flex items-center space-x-1.5">
                <span className="font-bold text-slate-100 font-mono tracking-tight text-base">tasmoctl</span>
                <span className="text-[10px] px-1.5 py-0.2 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-mono">v0.2</span>
              </div>
              <p className="text-[11px] text-slate-400 hidden sm:block">State-Aware Tasmota Coordinator</p>
            </div>
          </div>

          <div className="flex items-center space-x-3 text-xs font-mono">
            <div className={`flex items-center space-x-1.5 px-2.5 py-1 rounded-full border text-[11px] ${
              sseConnected ? 'bg-emerald-950/40 border-emerald-800/60 text-emerald-400' : 'bg-rose-950/40 border-rose-800/60 text-rose-400'
            }`}>
              <span className={`w-2 h-2 rounded-full ${sseConnected ? 'bg-emerald-400 animate-pulse' : 'bg-rose-400'}`}></span>
              <span>{sseConnected ? 'SYNCED' : 'CONNECTING'}</span>
            </div>

            <button 
              onClick={() => { fetchDevices(); fetchSchedules(); fetchLogs(); }}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition-colors"
              title="Refresh All"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </header>

      {/* ── Main Container ───────────────────────────────────────── */}
      <main className="flex-1 max-w-4xl w-full mx-auto px-4 py-4 sm:px-6 sm:py-6 space-y-5">
        
        {/* Header Action Bar */}
        <div className="flex items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold tracking-tight text-slate-100">
              {tab === 'devices' && 'Devices'}
              {tab === 'schedules' && 'Schedules'}
              {tab === 'logs' && 'Activity Logs'}
            </h1>
            <p className="text-xs text-slate-400">
              {tab === 'devices' && `${devices.length} registered targets`}
              {tab === 'schedules' && `${schedules.filter(s => s.enabled).length} active routines`}
              {tab === 'logs' && 'Live event history'}
            </p>
          </div>

          {tab === 'devices' && (
            <button
              onClick={() => setDeviceModal({ open: true, isEdit: false, id: null, form: { name: '', ip: '', port: 80 } })}
              className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold shadow-sm shadow-emerald-950 transition-all active:scale-95"
            >
              <Plus className="w-4 h-4" />
              <span>Add Device</span>
            </button>
          )}

          {tab === 'schedules' && (
            <button
              onClick={() => {
                if (devices.length === 0) return showToast('Add a device first', 'error');
                setScheduleModal({
                  open: true,
                  isEdit: false,
                  id: null,
                  form: {
                    device_id: devices[0]?.id || '',
                    label: '',
                    start_time: '18:00',
                    end_time: '23:00',
                    start_action: 'ON',
                    end_action: 'OFF',
                    mode: 'set_and_forget',
                    enabled: 1
                  }
                });
              }}
              className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold shadow-sm shadow-emerald-950 transition-all active:scale-95"
            >
              <Plus className="w-4 h-4" />
              <span>Add Routine</span>
            </button>
          )}
        </div>

        {/* ── TAB CONTENT: DEVICES ──────────────────────────────── */}
        {tab === 'devices' && (
          <div className="space-y-3">
            {devices.length === 0 ? (
              <div className="text-center py-16 px-4 border border-dashed border-slate-800 rounded-2xl bg-slate-900/30">
                <div className="w-12 h-12 mx-auto rounded-full bg-slate-800 flex items-center justify-center text-slate-400 mb-3">
                  <Power className="w-6 h-6" />
                </div>
                <h3 className="text-base font-semibold text-slate-200">No devices configured</h3>
                <p className="text-xs text-slate-400 max-w-xs mx-auto mt-1 mb-4">
                  Add your first Tasmota switch or smart plug to begin state coordination.
                </p>
                <button
                  onClick={() => setDeviceModal({ open: true, isEdit: false, id: null, form: { name: '', ip: '', port: 80 } })}
                  className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold"
                >
                  Add Device
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
                {devices.map(dev => {
                  const isOn = dev.live_state === 'ON';
                  const isToggling = togglingMap[dev.id];

                  return (
                    <div 
                      key={dev.id} 
                      className={`relative overflow-hidden rounded-2xl border p-4.5 flex flex-col justify-between transition-all duration-200 ${
                        isOn 
                          ? 'bg-slate-900/90 border-emerald-500/30 shadow-lg shadow-emerald-950/20' 
                          : 'bg-slate-900/60 border-slate-800/80 hover:border-slate-700'
                      }`}
                    >
                      {/* Top status bar indicator */}
                      <div className={`absolute top-0 left-0 right-0 h-1 transition-all ${
                        isOn ? 'bg-emerald-500' : (dev.live_state === 'OFF' ? 'bg-amber-500/60' : 'bg-slate-700')
                      }`} />

                      <div>
                        {/* Device Info & Status Pill */}
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <h3 className="font-semibold text-base text-slate-100 truncate tracking-tight">
                              {dev.name || 'Unnamed Switch'}
                            </h3>
                            <a 
                              href={`http://${dev.ip}:${dev.port}`} 
                              target="_blank" 
                              rel="noreferrer" 
                              className="inline-flex items-center space-x-1 text-xs font-mono text-slate-400 hover:text-emerald-400 transition-colors mt-0.5"
                            >
                              <span>{dev.ip}</span>
                              <ExternalLink className="w-3 h-3" />
                            </a>
                          </div>

                          <span className={`px-2 py-0.5 rounded-full text-[11px] font-mono font-bold tracking-wider uppercase border flex items-center space-x-1 shrink-0 ${
                            isOn 
                              ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30' 
                              : (dev.live_state === 'OFF' ? 'bg-slate-800 text-slate-400 border-slate-700' : 'bg-slate-800/50 text-slate-500 border-slate-800')
                          }`}>
                            <span className={`w-1.5 h-1.5 rounded-full ${isOn ? 'bg-emerald-400' : 'bg-slate-500'}`} />
                            <span>{dev.live_state || 'PROBING'}</span>
                          </span>
                        </div>

                        {/* Meta badge */}
                        <div className="mt-3 flex items-center space-x-2 text-[11px] font-mono text-slate-400">
                          <span className="px-2 py-0.5 rounded-md bg-slate-950/60 border border-slate-800">
                            {dev.schedule_count} {dev.schedule_count === 1 ? 'schedule' : 'schedules'}
                          </span>
                        </div>
                      </div>

                      {/* Bottom Mobile-Friendly Action Buttons */}
                      <div className="mt-5 pt-3 border-t border-slate-800/60 flex items-center justify-between gap-3">
                        {/* Tactile Power Button (Icon Only, Green for ON, Grey for OFF) */}
                        <button
                          onClick={() => handleToggle(dev)}
                          disabled={isToggling}
                          aria-label={isOn ? 'Turn Off' : 'Turn On'}
                          className={`flex-1 h-12 rounded-xl transition-all flex items-center justify-center active:scale-95 cursor-pointer disabled:opacity-50 select-none ${
                            isOn 
                              ? 'bg-emerald-500 hover:bg-emerald-400 text-slate-950 shadow-lg shadow-emerald-500/25 ring-2 ring-emerald-400/30' 
                              : 'bg-slate-800/90 hover:bg-slate-700 text-slate-400 hover:text-slate-200 border border-slate-700/80 shadow-sm'
                          }`}
                        >
                          <Power className={`w-5 h-5 transition-transform ${isToggling ? 'animate-spin' : ''}`} />
                        </button>

                        {/* Edit & Delete actions */}
                        <div className="flex items-center space-x-1 shrink-0">
                          <button
                            onClick={() => setDeviceModal({ open: true, isEdit: true, id: dev.id, form: { name: dev.name, ip: dev.ip, port: dev.port } })}
                            className="p-2.5 rounded-xl text-slate-400 hover:text-slate-200 hover:bg-slate-800 active:scale-95 transition-all"
                            title="Edit"
                          >
                            <Edit3 className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => deleteDevice(dev.id)}
                            className="p-2.5 rounded-xl text-rose-400/80 hover:text-rose-400 hover:bg-rose-950/30 active:scale-95 transition-all"
                            title="Delete"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>

                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* ── TAB CONTENT: SCHEDULES ────────────────────────────── */}
        {tab === 'schedules' && (
          <div className="space-y-3">
            {schedules.length === 0 ? (
              <div className="text-center py-16 px-4 border border-dashed border-slate-800 rounded-2xl bg-slate-900/30">
                <div className="w-12 h-12 mx-auto rounded-full bg-slate-800 flex items-center justify-center text-slate-400 mb-3">
                  <Clock className="w-6 h-6" />
                </div>
                <h3 className="text-base font-semibold text-slate-200">No schedules created</h3>
                <p className="text-xs text-slate-400 max-w-xs mx-auto mt-1 mb-4">
                  Automate device states with Set & Forget or continuous state enforcement.
                </p>
                <button
                  onClick={() => {
                    if (devices.length === 0) return showToast('Add a device first', 'error');
                    setScheduleModal({
                      open: true,
                      isEdit: false,
                      id: null,
                      form: {
                        device_id: devices[0]?.id || '',
                        label: '',
                        start_time: '18:00',
                        end_time: '23:00',
                        start_action: 'ON',
                        end_action: 'OFF',
                        mode: 'set_and_forget',
                        enabled: 1
                      }
                    });
                  }}
                  className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold"
                >
                  Create Schedule
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                {schedules.map(sched => (
                  <div 
                    key={sched.id} 
                    className="bg-slate-900/70 border border-slate-800/80 rounded-2xl p-4 flex flex-col justify-between space-y-3.5 hover:border-slate-700 transition-all"
                  >
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <h4 className="font-semibold text-slate-100 text-base truncate">
                            {sched.label || 'Standard Routine'}
                          </h4>
                          <p className="text-xs font-mono text-slate-400 mt-0.5">
                            Target: <span className="text-slate-200 font-medium">{sched.device_name || sched.ip}</span>
                          </p>
                        </div>

                        {/* Enable/Disable Toggle Pill */}
                        <button
                          onClick={() => toggleScheduleEnabled(sched)}
                          className={`px-2.5 py-1 rounded-full text-[10px] font-mono font-bold tracking-wider border transition-all active:scale-95 ${
                            sched.enabled 
                              ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30' 
                              : 'bg-slate-800 text-slate-500 border-slate-700'
                          }`}
                        >
                          {sched.enabled ? 'ACTIVE' : 'PAUSED'}
                        </button>
                      </div>

                      {/* Time Window & Action Details */}
                      <div className="mt-3.5 bg-slate-950/70 border border-slate-800/80 rounded-xl p-3 space-y-2 text-xs font-mono">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center space-x-1.5">
                            <Clock className="w-3.5 h-3.5 text-slate-400" />
                            <span className="text-slate-100 font-semibold text-sm">{sched.start_time}</span>
                            <span className="text-slate-500">→</span>
                            <span className="text-slate-100 font-semibold text-sm">{sched.end_time}</span>
                          </div>
                          <span className="text-[10px] px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400 uppercase">
                            {sched.mode === 'strict_enforce' ? 'Strict' : 'Set & Forget'}
                          </span>
                        </div>

                        <div className="pt-2 border-t border-slate-900/80 flex items-center justify-between text-[11px] text-slate-400">
                          <div>
                            <span>START: </span>
                            <span className={`font-bold px-1.5 py-0.5 rounded ${
                              sched.start_action === 'ON' ? 'text-emerald-400 bg-emerald-500/10' : 'text-amber-400 bg-amber-500/10'
                            }`}>
                              {sched.start_action || sched.target_state || 'ON'}
                            </span>
                          </div>
                          <div>
                            <span>END: </span>
                            <span className={`font-bold px-1.5 py-0.5 rounded ${
                              sched.end_action === 'OFF' ? 'text-amber-400 bg-amber-500/10' : 'text-emerald-400 bg-emerald-500/10'
                            }`}>
                              {sched.end_action || 'OFF'}
                            </span>
                          </div>
                        </div>
                      </div>
                    </div>

                    {/* Actions */}
                    <div className="pt-2 border-t border-slate-800/60 flex items-center justify-end space-x-1">
                      <button
                        onClick={() => setScheduleModal({
                          open: true,
                          isEdit: true,
                          id: sched.id,
                          form: {
                            device_id: sched.device_id,
                            label: sched.label,
                            start_time: sched.start_time,
                            end_time: sched.end_time,
                            start_action: sched.start_action || sched.target_state || 'ON',
                            end_action: sched.end_action || 'OFF',
                            mode: sched.mode || 'set_and_forget',
                            enabled: sched.enabled
                          }
                        })}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors"
                      >
                        <Edit3 className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => deleteSchedule(sched.id)}
                        className="p-1.5 rounded-lg text-rose-400/80 hover:text-rose-400 hover:bg-rose-950/30 transition-colors"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>

                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* ── TAB CONTENT: LOGS ─────────────────────────────────── */}
        {tab === 'logs' && (
          <div className="bg-slate-900/60 border border-slate-800/80 rounded-2xl overflow-hidden shadow-sm">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <span className="text-xs font-mono font-semibold text-slate-300">RECENT DISPATCHES</span>
              <button 
                onClick={fetchLogs}
                className="text-xs font-mono px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition-colors"
              >
                Refresh
              </button>
            </div>

            <div className="overflow-x-auto max-h-[500px] overflow-y-auto font-mono text-xs divide-y divide-slate-800/40">
              {logs.length === 0 ? (
                <div className="p-8 text-center text-slate-500">No events logged yet.</div>
              ) : (
                logs.map(log => (
                  <div key={log.id} className="p-3.5 hover:bg-slate-800/20 flex flex-col sm:flex-row sm:items-center justify-between gap-1.5">
                    <div className="flex items-center space-x-2">
                      <span className="text-slate-400 text-[11px] whitespace-nowrap">{log.ts}</span>
                      <span className="font-semibold text-slate-200">{log.device_ip}</span>
                      <span className="text-slate-300 font-medium">{log.action}</span>
                    </div>

                    <div className="flex items-center space-x-2 sm:justify-end">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold tracking-wider ${
                        log.result === 'OK' 
                          ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20' 
                          : 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
                      }`}>
                        {log.result}
                      </span>
                      {log.detail && (
                        <span className="text-slate-400 text-[11px] truncate max-w-xs">{log.detail}</span>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

      </main>

      {/* ── Mobile Bottom Navigation Bar ─────────────────────────── */}
      <nav className="fixed bottom-0 left-0 right-0 z-40 bg-slate-900/90 backdrop-blur-lg border-t border-slate-800/90 px-4 py-2 flex items-center justify-around sm:hidden">
        <button
          onClick={() => setTab('devices')}
          className={`flex flex-col items-center py-1 px-3 rounded-xl transition-all active:scale-95 ${
            tab === 'devices' ? 'text-emerald-400 font-semibold' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          <Power className="w-5 h-5 mb-0.5" />
          <span className="text-[10px] font-mono">Devices</span>
        </button>

        <button
          onClick={() => setTab('schedules')}
          className={`flex flex-col items-center py-1 px-3 rounded-xl transition-all active:scale-95 ${
            tab === 'schedules' ? 'text-emerald-400 font-semibold' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          <Clock className="w-5 h-5 mb-0.5" />
          <span className="text-[10px] font-mono">Routines</span>
        </button>

        <button
          onClick={() => setTab('logs')}
          className={`flex flex-col items-center py-1 px-3 rounded-xl transition-all active:scale-95 ${
            tab === 'logs' ? 'text-emerald-400 font-semibold' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          <ListFilter className="w-5 h-5 mb-0.5" />
          <span className="text-[10px] font-mono">Logs</span>
        </button>
      </nav>

      {/* ── Desktop Tab Switcher ─────────────────────────────────── */}
      <div className="hidden sm:flex fixed bottom-6 left-1/2 -translate-x-1/2 z-40 bg-slate-900/90 backdrop-blur-md border border-slate-800 p-1 rounded-2xl shadow-xl shadow-black/40">
        <button
          onClick={() => setTab('devices')}
          className={`px-4 py-1.5 rounded-xl text-xs font-medium font-mono transition-all ${
            tab === 'devices' ? 'bg-slate-800 text-white shadow-sm' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          Devices ({devices.length})
        </button>
        <button
          onClick={() => setTab('schedules')}
          className={`px-4 py-1.5 rounded-xl text-xs font-medium font-mono transition-all ${
            tab === 'schedules' ? 'bg-slate-800 text-white shadow-sm' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          Schedules ({schedules.length})
        </button>
        <button
          onClick={() => setTab('logs')}
          className={`px-4 py-1.5 rounded-xl text-xs font-medium font-mono transition-all ${
            tab === 'logs' ? 'bg-slate-800 text-white shadow-sm' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          Logs
        </button>
      </div>

      {/* ── Notification Toast ────────────────────────────────────── */}
      {toast && (
        <div className={`fixed top-4 left-4 right-4 sm:left-auto sm:right-6 sm:w-auto z-50 px-4 py-3 rounded-2xl border text-xs shadow-2xl flex items-center space-x-2.5 font-mono backdrop-blur-md animate-in fade-in slide-in-from-top-2 ${
          toast.type === 'error' ? 'bg-rose-950/90 border-rose-800 text-rose-200' : 'bg-emerald-950/90 border-emerald-800 text-emerald-200'
        }`}>
          {toast.type === 'error' ? <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" /> : <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />}
          <span>{toast.message}</span>
        </div>
      )}

      {/* ── MODAL: ADD / EDIT DEVICE ──────────────────────────────── */}
      {deviceModal.open && (
        <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-slate-900 border border-slate-800 w-full sm:max-w-md rounded-t-3xl sm:rounded-2xl p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-100">
                {deviceModal.isEdit ? 'Edit Device' : 'Register Tasmota Device'}
              </h3>
              <button 
                onClick={() => setDeviceModal(prev => ({ ...prev, open: false }))}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-200"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={saveDevice} className="space-y-3.5">
              <div>
                <label className="block text-[11px] font-mono text-slate-400 mb-1">NAME</label>
                <input
                  type="text"
                  value={deviceModal.form.name}
                  onChange={e => setDeviceModal(prev => ({ ...prev, form: { ...prev.form, name: e.target.value } }))}
                  placeholder="e.g. Balcony Light"
                  className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm text-slate-100 focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label className="block text-[11px] font-mono text-slate-400 mb-1">IP ADDRESS *</label>
                <input
                  type="text"
                  value={deviceModal.form.ip}
                  onChange={e => setDeviceModal(prev => ({ ...prev, form: { ...prev.form, ip: e.target.value } }))}
                  placeholder="10.60.0.x"
                  required
                  className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm font-mono text-slate-100 focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label className="block text-[11px] font-mono text-slate-400 mb-1">HTTP PORT</label>
                <input
                  type="number"
                  value={deviceModal.form.port}
                  onChange={e => setDeviceModal(prev => ({ ...prev, form: { ...prev.form, port: parseInt(e.target.value) || 80 } }))}
                  className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm font-mono text-slate-100 focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div className="pt-2 flex items-center justify-end space-x-2">
                <button
                  type="button"
                  onClick={() => setDeviceModal(prev => ({ ...prev, open: false }))}
                  className="px-4 py-2.5 rounded-xl text-xs font-mono text-slate-400 hover:text-slate-200"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold font-mono"
                >
                  Save Device
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── MODAL: ADD / EDIT SCHEDULE ────────────────────────────── */}
      {scheduleModal.open && (
        <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-slate-900 border border-slate-800 w-full sm:max-w-md rounded-t-3xl sm:rounded-2xl p-6 shadow-2xl space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-100">
                {scheduleModal.isEdit ? 'Edit Routine' : 'Create Routine'}
              </h3>
              <button 
                onClick={() => setScheduleModal(prev => ({ ...prev, open: false }))}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-200"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={saveSchedule} className="space-y-3.5">
              <div>
                <label className="block text-[11px] font-mono text-slate-400 mb-1">TARGET DEVICE *</label>
                <select
                  disabled={scheduleModal.isEdit}
                  value={scheduleModal.form.device_id}
                  onChange={e => setScheduleModal(prev => ({ ...prev, form: { ...prev.form, device_id: parseInt(e.target.value) } }))}
                  className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm text-slate-100 focus:outline-none focus:border-emerald-500"
                >
                  {devices.map(d => (
                    <option key={d.id} value={d.id}>{d.name || d.ip} ({d.ip})</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-mono text-slate-400 mb-1">ROUTINE LABEL</label>
                <input
                  type="text"
                  value={scheduleModal.form.label}
                  onChange={e => setScheduleModal(prev => ({ ...prev, form: { ...prev.form, label: e.target.value } }))}
                  placeholder="e.g. Evening Garden Lights"
                  className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm text-slate-100 focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-mono text-slate-400 mb-1">START TIME</label>
                  <input
                    type="time"
                    value={scheduleModal.form.start_time}
                    onChange={e => setScheduleModal(prev => ({ ...prev, form: { ...prev.form, start_time: e.target.value } }))}
                    className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm font-mono text-slate-100 focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-mono text-slate-400 mb-1">END TIME</label>
                  <input
                    type="time"
                    value={scheduleModal.form.end_time}
                    onChange={e => setScheduleModal(prev => ({ ...prev, form: { ...prev.form, end_time: e.target.value } }))}
                    className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm font-mono text-slate-100 focus:outline-none focus:border-emerald-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-mono text-slate-400 mb-1">AT START</label>
                  <select
                    value={scheduleModal.form.start_action}
                    onChange={e => setScheduleModal(prev => ({ ...prev, form: { ...prev.form, start_action: e.target.value } }))}
                    className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm text-slate-100 focus:outline-none focus:border-emerald-500 font-mono"
                  >
                    <option value="ON">Turn ON</option>
                    <option value="OFF">Turn OFF</option>
                    <option value="NOTHING">Do Nothing</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-mono text-slate-400 mb-1">AT END</label>
                  <select
                    value={scheduleModal.form.end_action}
                    onChange={e => setScheduleModal(prev => ({ ...prev, form: { ...prev.form, end_action: e.target.value } }))}
                    className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm text-slate-100 focus:outline-none focus:border-emerald-500 font-mono"
                  >
                    <option value="OFF">Turn OFF</option>
                    <option value="ON">Turn ON</option>
                    <option value="NOTHING">Do Nothing</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-mono text-slate-400 mb-1">EXECUTION MODE</label>
                <select
                  value={scheduleModal.form.mode}
                  onChange={e => setScheduleModal(prev => ({ ...prev, form: { ...prev.form, mode: e.target.value } }))}
                  className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm text-slate-100 focus:outline-none focus:border-emerald-500"
                >
                  <option value="set_and_forget">Set and Forget (Leaves manual control alone)</option>
                  <option value="strict_enforce">Strict Enforce (Re-enforces on dirty power reboot)</option>
                </select>
              </div>

              <div className="pt-2 flex items-center justify-end space-x-2">
                <button
                  type="button"
                  onClick={() => setScheduleModal(prev => ({ ...prev, open: false }))}
                  className="px-4 py-2.5 rounded-xl text-xs font-mono text-slate-400 hover:text-slate-200"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold font-mono"
                >
                  Save Routine
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

    </div>
  );
}
