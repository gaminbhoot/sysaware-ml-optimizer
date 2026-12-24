import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { KeyRound, Plug, User } from 'lucide-react';
import { useStore } from '../context/StoreContext';
import { api, API_KEY_STORAGE, fetchApi, getCredential } from '../lib/api';
import { Card } from '../components/ui/Card';
import { ConnectDevice } from '../components/settings/ConnectDevice';
import type { Runtime } from '../types';

const ACCESS = {
  checking: 'Checking…',
  connected: 'Connected with the saved key.',
  paired: 'Connected. This device was added with a QR code.',
  open: 'Connected. This device does not need a key.',
  denied: 'This server needs a valid API key. On a phone, scan the QR code from Settings on the main computer instead.',
  offline: 'The SysAware server is not responding.',
};
const RUNTIMES: Record<Runtime, { label: string; port: number }> = {
  lmstudio: { label: 'LM Studio', port: 1234 },
  ollama: { label: 'Ollama', port: 11434 },
};
const INPUT = 'w-full bg-black/40 border border-white/10 rounded-xl px-4 py-2.5 text-sm text-white focus:outline-none focus:border-emerald/40 focus:ring-1 focus:ring-emerald/50';
const BUTTON = 'px-4 py-2.5 rounded-xl text-sm bg-white/[0.05] border border-white/10 text-white hover:bg-white/10 disabled:opacity-50 focus:outline-none focus:ring-1 focus:ring-emerald/50';

async function checkAccess(): Promise<keyof typeof ACCESS> {
  try {
    const response = await fetchApi('/api/fleet/active');
    if (response.status === 401) return 'denied';
    if (!response.ok) return 'offline';
    const credential = getCredential();
    if (!credential) return 'open';
    return credential.source === 'device' ? 'paired' : 'connected';
  } catch {
    return 'offline';
  }
}

export const Settings = () => {
  const navigate = useNavigate();
  const returnTo: string | undefined = useLocation().state?.returnTo;
  const {
    lmStudioHost, setLmStudioHost, lmStudioPort, setLmStudioPort,
    selectedClient, setSelectedClient, displayName, setDisplayName,
  } = useStore();
  const [key, setKey] = useState(() => sessionStorage.getItem(API_KEY_STORAGE) || '');
  const [access, setAccess] = useState<keyof typeof ACCESS>('checking');
  const [runtimeStatus, setRuntimeStatus] = useState('');
  const [testing, setTesting] = useState(false);

  useEffect(() => { void checkAccess().then(setAccess); }, []);

  const saveKey = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = key.trim();
    if (trimmed) sessionStorage.setItem(API_KEY_STORAGE, trimmed);
    else sessionStorage.removeItem(API_KEY_STORAGE);
    setAccess('checking');
    const result = await checkAccess();
    setAccess(result);
    if (returnTo && result !== 'denied' && result !== 'offline') navigate(returnTo);
  };

  const testRuntime = async () => {
    setTesting(true);
    setRuntimeStatus('');
    try {
      const { length } = await api.listRuntimeModels(selectedClient, lmStudioHost, lmStudioPort);
      setRuntimeStatus(`Connected. ${length} ${length === 1 ? 'model' : 'models'} available.`);
    } catch (error) {
      setRuntimeStatus(error instanceof Error ? error.message : 'Could not connect.');
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="pt-10 pb-24 px-6 md:pt-14 md:pb-12 md:px-12 max-w-3xl">
      <h1 className="text-4xl md:text-5xl font-light tracking-tighter mb-10">Settings</h1>
      <div className="space-y-6">
        <Card>
          <h2 className="text-lg text-white mb-2 flex items-center gap-2"><Plug size={18} className="text-muted" /> Model runtime</h2>
          <p className="text-sm text-muted mb-6">The app that runs your models, on the same computer as the SysAware server.</p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-4">
            <label className="text-sm text-silver space-y-2">
              <span>App</span>
              <select
                className={INPUT}
                value={selectedClient}
                onChange={event => {
                  const runtime = event.target.value as Runtime;
                  setSelectedClient(runtime);
                  setLmStudioPort(RUNTIMES[runtime].port);
                  setRuntimeStatus('');
                }}
              >
                {Object.entries(RUNTIMES).map(([id, { label }]) => <option key={id} value={id}>{label}</option>)}
              </select>
            </label>
            <label className="text-sm text-silver space-y-2">
              <span>Host</span>
              <input className={INPUT} value={lmStudioHost} onChange={event => setLmStudioHost(event.target.value)} />
            </label>
            <label className="text-sm text-silver space-y-2">
              <span>Port</span>
              <input className={INPUT} type="number" min={1} max={65535} value={lmStudioPort || ''} onChange={event => setLmStudioPort(Number(event.target.value))} />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <button className={BUTTON} onClick={testRuntime} disabled={testing}>{testing ? 'Testing…' : 'Test connection'}</button>
            <p role="status" className="text-sm text-silver">{runtimeStatus}</p>
          </div>
        </Card>

        <Card>
          <h2 className="text-lg text-white mb-2 flex items-center gap-2"><KeyRound size={18} className="text-muted" /> Access key</h2>
          <p className="text-sm text-muted mb-6">
            Works like a password for this server. The computer running SysAware does not need it. Other devices do, unless you add them with a QR code. It is forgotten when you close this tab.
          </p>
          <form onSubmit={saveKey} className="flex flex-col sm:flex-row gap-3 mb-4">
            <input type="password" aria-label="Access key" autoComplete="off" className={INPUT} value={key} onChange={event => setKey(event.target.value)} placeholder="SYSAWARE_API_KEY from the server" />
            <button type="submit" className={BUTTON}>Save</button>
          </form>
          <p role="status" className={access === 'denied' || access === 'offline' ? 'text-sm text-rose-300' : 'text-sm text-silver'}>{ACCESS[access]}</p>
        </Card>

        <ConnectDevice canManage={access === 'connected' || access === 'open'} />

        <Card>
          <h2 className="text-lg text-white mb-4 flex items-center gap-2"><User size={18} className="text-muted" /> Personal</h2>
          <label className="block text-sm text-silver space-y-2">
            <span>Name shown in the chat greeting</span>
            <input className={INPUT} value={displayName} onChange={event => setDisplayName(event.target.value)} maxLength={40} />
          </label>
        </Card>
      </div>
    </div>
  );
};
