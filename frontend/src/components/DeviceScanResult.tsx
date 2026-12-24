import { Cpu, HardDrive, Monitor, Smartphone, Zap } from 'lucide-react';
import type { DeviceScan } from '../lib/deviceScan';
import { StatCard } from './SystemStatsList';

const NOT_SHARED = 'Not shared by browser';

export const DeviceScanResult = ({ scan }: { scan: DeviceScan }) => (
  <section aria-labelledby="device-scan-title" className="mb-12">
    <h2 id="device-scan-title" className="text-xl md:text-2xl font-light text-white">This device</h2>
    <p role="status" className="text-sm text-white/50 mt-2 mb-6">
      Read by this browser and kept on this device. Browsers hide the exact model and may round or limit some values.
    </p>
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 md:gap-6">
      <StatCard label="Device" value={scan.device} icon={Smartphone} />
      <StatCard label="Graphics" value={scan.gpu ?? NOT_SHARED} icon={Zap} />
      <StatCard label="CPU Threads" value={scan.cpuThreads ?? NOT_SHARED} icon={Cpu} />
      <StatCard label="Memory" value={scan.memoryGb ? `About ${scan.memoryGb} GB` : NOT_SHARED} icon={HardDrive} />
      <StatCard label="Screen (pixels)" value={scan.screen} icon={Monitor} />
    </div>
  </section>
);
