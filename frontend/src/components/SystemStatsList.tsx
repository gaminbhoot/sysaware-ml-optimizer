import { Activity, Cpu, Monitor, HardDrive, Zap } from 'lucide-react';
import { SkeletonList } from './ui/Skeleton';

export const StatCard = ({ label, value, icon: Icon }: { label: string, value: string | number, icon: any }) => {
  const getValueFontSize = (val: string | number) => {
    if (typeof val !== 'string') return 'text-xl md:text-3xl';
    if (val.length > 30) return 'text-base md:text-lg leading-snug';
    if (val.length > 15) return 'text-lg md:text-xl leading-snug';
    return 'text-xl md:text-3xl';
  };

  return (
    <div
      className="glass-card p-5 md:p-6 flex flex-col justify-between min-h-[140px] md:min-h-[160px] h-auto"
    >
      <div className="flex items-center gap-3">
        <div className="p-2 rounded-lg bg-white/5 text-white/50 shrink-0">
          <Icon size={18} />
        </div>
        <span className="text-luxury-mono text-[10px] md:text-[11px]">{label}</span>
      </div>
      <div className={`font-sans font-bold text-white tracking-tight break-words mt-4 ${getValueFontSize(value)}`}>
        {value}
      </div>
    </div>
  );
};

interface SystemStatsListProps {
  loading: boolean;
  systemProfile: any;
}

export const SystemStatsList = ({ loading, systemProfile }: SystemStatsListProps) => {
  if (loading && !systemProfile) {
    return <SkeletonList label="Checking this computer" count={8} className="grid grid-cols-1 sm:grid-cols-2 gap-4 md:gap-6" itemClassName="h-[140px] md:h-[160px] rounded-3xl" />;
  }

  if (!systemProfile) {
    return (
      <div className="w-full h-96 glass-card flex items-center justify-center text-white/30 font-mono text-sm border-dashed">
        Failed to load telemetry. Check server connection.
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 md:gap-6">
      <StatCard label="Platform" value={systemProfile.os || 'Unknown'} icon={Monitor}/>
      <StatCard label="CPU Cores" value={systemProfile.cpu_cores || 0} icon={Cpu}/>
      <StatCard label="Total RAM" value={`${(systemProfile.ram_gb || 0).toFixed(1)} GB`} icon={HardDrive}/>
      <StatCard 
        label="Accelerator" 
        value={systemProfile.gpu_available ? (systemProfile.gpu_backend || 'Generic').toUpperCase() : 'CPU Only'} 
        icon={Activity}
      />
      <StatCard 
        label="dGPU" 
        value={systemProfile.dgpu_name !== 'None' ? systemProfile.dgpu_name : 'None'} 
        icon={Zap}
      />
      <StatCard 
        label="iGPU" 
        value={systemProfile.igpu_name !== 'None' ? systemProfile.igpu_name : 'None'} 
        icon={Monitor}
      />
      <StatCard 
        label="NPU" 
        value={systemProfile.npu_available ? systemProfile.npu_name : 'None'} 
        icon={Cpu}
      />
      <StatCard 
        label="Available RAM" 
        value={`${(systemProfile.ram_available_gb || 0).toFixed(1)} GB`} 
        icon={Activity}
      />
    </div>
  );
};
