import { useEffect, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { api } from '../../lib/api';
import type { Device } from '../../lib/api';
import { SkeletonList } from '../ui/Skeleton';
import { useNotification } from '../../context/NotificationContext';

const BUTTON = 'px-4 py-2.5 rounded-xl text-sm bg-white/[0.05] border border-white/10 text-white hover:bg-white/10 focus:outline-none focus:ring-1 focus:ring-emerald/50';

export const DevicePairing = () => {
  const { addNotification } = useNotification();
  const [devices, setDevices] = useState<Device[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [code, setCode] = useState<{ url: string; expires_in: number } | null>(null);

  const showError = (error: unknown) => addNotification({
    type: 'error', message: error instanceof Error ? error.message : 'Could not reach the server.',
  });

  useEffect(() => { void api.listDevices().then(setDevices, () => {}).finally(() => setIsLoading(false)); }, []);

  // While the QR code is on screen, watch for the device that scans it.
  useEffect(() => {
    if (!code) return;
    const known = new Set(devices.map(device => device.id));
    const poll = setInterval(async () => {
      const latest = await api.listDevices().catch(() => null);
      const added = latest?.find(device => !known.has(device.id));
      if (!latest || !added) return;
      setDevices(latest);
      setCode(null);
      addNotification({ type: 'success', message: `${added.name} is connected.` });
    }, 2000);
    const expire = setTimeout(() => setCode(null), code.expires_in * 1000);
    return () => { clearInterval(poll); clearTimeout(expire); };
  }, [code, devices, addNotification]);

  const remove = async (id: number) => {
    try {
      await api.removeDevice(id);
      setDevices(current => current.filter(device => device.id !== id));
    } catch (error) {
      showError(error);
    }
  };

  return (
    <div className="space-y-4">
      {code ? (
        <div className="flex flex-col sm:flex-row sm:items-center gap-6">
          <div className="bg-white p-4 rounded-xl self-start">
            <QRCodeSVG value={code.url} size={200} title="QR code that connects a device" />
          </div>
          <div className="space-y-4 text-sm text-silver">
            <p>Scan this with the phone's camera. The phone must be on the same Wi-Fi.</p>
            {code.url.startsWith('https:') && (
              <p>The phone will warn that the connection is not private, because this computer made its own certificate. Check that the address is {new URL(code.url).host}, then choose Advanced and continue.</p>
            )}
            <p>It works once and expires after {code.expires_in / 60} minutes. Anyone who scans it can use this server.</p>
            <button className={BUTTON} onClick={() => setCode(null)}>Hide code</button>
          </div>
        </div>
      ) : (
        <button className={BUTTON} onClick={() => void api.createDeviceCode().then(setCode, showError)}>Add a device</button>
      )}
      {isLoading && <SkeletonList label="Loading connected devices" count={2} className="space-y-2" itemClassName="h-10" />}
      {devices.length > 0 && (
        <ul aria-label="Connected devices" className="divide-y divide-white/5">
          {devices.map(device => (
            <li key={device.id} className="flex items-center justify-between gap-4 py-3 text-sm">
              <span className="text-white">{device.name} <span className="text-muted">added {new Date(device.created_at).toLocaleDateString()}</span></span>
              <button onClick={() => void remove(device.id)} aria-label={`Remove ${device.name}`} className="text-muted hover:text-white underline">Remove</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};
