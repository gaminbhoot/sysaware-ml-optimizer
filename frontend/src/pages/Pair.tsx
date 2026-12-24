import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../lib/api';

function deviceName(): string {
  const agent = navigator.userAgent;
  return ['iPhone', 'iPad', 'Android', 'Windows', 'Macintosh', 'Linux'].find(name => agent.includes(name))?.replace('Macintosh', 'Mac') ?? 'Device';
}

/** Opened by scanning the QR code from Settings. The one-time code is after the "#". */
export const Pair = () => {
  const navigate = useNavigate();
  const started = useRef(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    api.claimDevice(window.location.hash.slice(1), deviceName()).then(
      () => navigate('/prompt', { replace: true }),
      reason => setError(reason instanceof Error ? reason.message : 'Could not reach the server.'),
    );
  }, [navigate]);

  return (
    <main className="min-h-screen flex items-center justify-center bg-[#050505] text-white p-8 text-center">
      {error
        ? <p role="alert">{error}<br />Select "Add a device" in Settings on the main computer to get a new code.</p>
        : <p role="status">Connecting this device…</p>}
    </main>
  );
};
