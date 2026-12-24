import { useState } from 'react';
import { MonitorSmartphone } from 'lucide-react';
import { Card } from '../ui/Card';
import { useNotification } from '../../context/NotificationContext';

const SHELLS = {
  unix: { label: 'macOS / Linux', setKey: 'export SYSAWARE_API_KEY="your_api_key"' },
  windows: { label: 'Windows PowerShell', setKey: '$env:SYSAWARE_API_KEY="your_api_key"' },
};

export const ConnectDevice = () => {
  const { addNotification } = useNotification();
  const [shell, setShell] = useState<keyof typeof SHELLS>('unix');
  const [copied, setCopied] = useState('');
  const { origin, hostname } = window.location;
  const isLocal = ['localhost', '127.0.0.1', '[::1]'].includes(hostname);
  const hub = isLocal ? origin.replace(hostname, '<this-computer-ip>') : origin;
  const cli = (args: string) => `${SHELLS[shell].setKey}\npython backend/sysaware/cli.py ${args} --server "${hub}"`;

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(text);
      setTimeout(() => setCopied(''), 2000);
    } catch {
      addNotification({ type: 'error', message: 'Clipboard unavailable. Select the text to copy it.' });
    }
  };

  const snippet = (label: string, text: string) => (
    <div>
      <div className="flex items-center justify-between mb-2">
        <p className="text-sm text-silver">{label}</p>
        <button onClick={() => copy(text)} aria-label={`Copy: ${label}`} className="text-sm text-muted hover:text-white underline">
          {copied === text ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto rounded-xl bg-black/30 border border-white/5 p-3 text-xs text-silver"><code>{text}</code></pre>
    </div>
  );

  return (
    <Card>
      <h2 className="text-lg text-white mb-2 flex items-center gap-2"><MonitorSmartphone size={18} className="text-muted" /> Other devices</h2>
      <p className="text-sm text-muted mb-6">Optional. Phones and other computers on your network can use the model running here.</p>
      {isLocal && (
        <p className="text-sm text-silver mb-6">
          Other devices can only connect if the server was started with <code>SYSAWARE_BIND=0.0.0.0</code> and an API key. Replace <code>&lt;this-computer-ip&gt;</code> with this computer's network address.
        </p>
      )}
      <div className="space-y-6">
        {snippet('Chat from a phone or browser: open this address', `${hub}/prompt`)}
        <details>
          <summary className="cursor-pointer text-sm text-silver">Benchmark another computer</summary>
          <div className="mt-4 space-y-6">
            <p className="text-sm text-muted">Run these from a copy of SysAware on that computer. Results appear in Fleet.</p>
            <label className="flex items-center gap-3 text-sm text-silver">
              Terminal
              <select value={shell} onChange={event => setShell(event.target.value as keyof typeof SHELLS)} className="bg-background border border-white/10 rounded-lg px-3 py-2 text-white">
                {Object.entries(SHELLS).map(([id, { label }]) => <option key={id} value={id}>{label}</option>)}
              </select>
            </label>
            {snippet('Run one benchmark', cli('--model-path "/path/to/model.safetensors"'))}
            {snippet('Stay visible in Fleet', cli('--fleet-monitor'))}
          </div>
        </details>
      </div>
    </Card>
  );
};
